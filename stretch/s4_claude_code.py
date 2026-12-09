"""S4: let `claude -p` propose the diff from the same dev-only prompt, then send it through guard, lock, val and gate."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, read_json, require_scratch_workspace, write_json

from starter.guard import check_candidate
from starter.propose import build_reflection_prompt, make_candidate, parse_proposal
from tools.lock import val_index

NAME = "s4_claude"


def cli(*args):
    result = subprocess.run([sys.executable, "run.py", *args], cwd=ROOT, capture_output=True, text=True)
    return result.returncode, (result.stdout + result.stderr).strip()


def ask_claude(messages):
    with tempfile.TemporaryDirectory() as empty:
        result = subprocess.run(
            ["claude", "-p", "--tools", "", "--system-prompt", messages[0]["content"], "--no-session-persistence",
             "--disable-slash-commands", "--strict-mcp-config", "--output-format", "json"],
            input=messages[1]["content"], cwd=empty, capture_output=True, text=True, encoding="utf-8", timeout=300)
    if result.returncode:
        raise SystemExit("claude -p failed: " + result.stderr[-500:])
    return json.loads(result.stdout)


def main():
    require_scratch_workspace()
    core = {"gate": read_json(ROOT / "results/gate_report.json"), "candidate": read_json(ROOT / "results/candidate.json")}
    for stale in ("candidates/v1", "candidates/v1.diff"):
        path = ROOT / stale
        shutil.rmtree(path) if path.is_dir() else path.unlink(missing_ok=True)
    for stale in ("candidate.json", "lock.json", "gate_report.json", "runs/v0-val.jsonl", "runs/v1-val.jsonl"):
        (ROOT / "results" / stale).unlink(missing_ok=True)

    base = ROOT / "versions/v0"
    clusters = read_json(ROOT / "results/failure_clusters.json")
    messages = build_reflection_prompt(clusters, base)
    payload = json.loads(messages[-1]["content"])
    reply = ask_claude(messages)
    text = reply["result"].strip()
    fenced = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", text, re.DOTALL)
    proposal = parse_proposal(fenced[1] if fenced else text)
    make_candidate(proposal, base, ROOT / "candidates" / NAME)
    guard = check_candidate(base, ROOT / "candidates" / NAME, read_json(ROOT / "MUTABLE.json"), val_index(ROOT))
    diff = (ROOT / "candidates" / f"{NAME}.diff").read_text(encoding="utf-8")
    decision, reasons, stats = "GUARD_REJECTED", list(guard.reason_codes), {}
    if guard.ok:
        code, text = cli("lock", "--candidate", NAME)
        if code:
            decision, reasons = "LOCK_FAILED", [text]
        else:
            cli("val", "--version", "v1", "--candidate", NAME)
            cli("gate")
            report = read_json(ROOT / "results/gate_report.json")
            decision, reasons = report["decision"], report["reasons"]
            stats = {k: v for k, v in report.get("stats", {}).items() if k != "flips"}
    cstats = {k: v for k, v in core["gate"]["stats"].items() if k != "flips"}
    show = lambda s, key: s.get(key, "n/a")
    rows = "".join(f"| {label} | {show(cstats, key)} | {show(stats, key)} |\n" for label, key in (
        ("b (fixed)", "b"), ("c (broken)", "c"), ("c protected", "c_protected"), ("delta pass (pp)", "delta_pp"),
        ("McNemar p", "p_value"), ("token change (%)", "token_increase_pct")))
    usage = reply.get("usage", {})
    document = f"""# S4: Claude Code proposer

## Input

- Command: `claude -p --tools "" --system-prompt <system message> --no-session-persistence --disable-slash-commands --strict-mcp-config --output-format json`, run from an empty temporary folder, so it could not read any file of the repo.
- Content sent: the two messages built by `starter/propose.py::build_reflection_prompt`, which are the dev-only cards ({', '.join(f"{c['key']} x{c['count']}" for c in payload['cards'])}) and the v0 prompt, skills and memory. No val, evaluator, budget or threshold text.
- Tokens reported by the CLI: input {usage.get('input_tokens', 'n/a')}, output {usage.get('output_tokens', 'n/a')}.
- Mode of the val run: {read_json(ROOT / 'results/preflight.json').get('llm_mode', 'mock')} (same as the core candidate).

## Proposal

- change_type: `{proposal.change_type}`, target_file: `{proposal.target_file}`, target_cluster: `{proposal.target_cluster}`
- hypothesis: {proposal.hypothesis}
- predicted_delta_pp: {proposal.predicted_delta_pp}, predicted_token_change_pct: {proposal.predicted_token_change_pct}

```diff
{diff.rstrip()}
```

## Guard and gate

- Guard: {'ok' if guard.ok else 'rejected ' + ', '.join(guard.reason_codes)}
- Decision: **{decision}**
- Reasons: {'; '.join(reasons) if reasons else 'none'}

| Metric | My core candidate (idea.json) | Claude Code candidate |
|---|---:|---:|
{rows}
"""
    (ROOT / "results/s4_claude_code.md").write_text(document, encoding="utf-8", newline="\n")
    print(json.dumps({"decision": decision, "reasons": reasons}))


if __name__ == "__main__":
    main()
