"""S3: optimise the v0 system prompt with DSPy GEPA on dev tasks, then lock, val-pair and gate it like the core candidate.

Needs `uv sync --locked --extra stretch`, a live OPENROUTER_API_KEY in the environment, and a workspace without .git.
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, read_json, require_scratch_workspace, write_json

import dspy

from evaluator.score import score_result
from harness.contracts import tree_hash
from harness.llm import DEFAULT_MODEL
from harness.patch_policy import PatchRejected, apply_patch, parse_patch
from harness.sandbox import TestResult, run_tests
from starter.guard import check_candidate
from starter.propose import Proposal, make_candidate
from tools.lock import val_index

MAX_METRIC_CALLS = 50
NAME = "s3_gepa"
calls = {"metric": 0}


def load_tasks():
    tasks = []
    for path in sorted((ROOT / "tasks/dev").iterdir()):
        meta = read_json(path / "meta.json")
        example = dspy.Example(
            task_id=meta["task_id"], issue=(path / "issue.md").read_text(encoding="utf-8"),
            source=(path / "src/minilib.py").read_text(encoding="utf-8"),
            visible_test=(path / "tests/test_visible.py").read_text(encoding="utf-8"),
            hidden=(ROOT / "evaluator/hidden" / meta["task_id"] / "test_hidden.py").read_text(encoding="utf-8"),
        ).with_inputs("issue", "source", "visible_test")
        tasks.append(example)
    return tasks


def judge(example, text):
    if "```" not in text:
        text = "```python\n" + text.strip() + "\n```"
    try:
        fixed = apply_patch(example.source, parse_patch(text))
    except PatchRejected as exc:
        return 0.0, f"The patch was rejected by the patch policy: {exc}"
    combined = run_tests(fixed, {"test_visible.py": example.visible_test, "test_hidden.py": example.hidden})
    if combined.timed_out or combined.error:
        return 0.0, "The patched function timed out or crashed the test run."
    visible = [item for item in combined.failed if item.startswith("test_visible.py::")]
    hidden = [item for item in combined.failed if item.startswith("test_hidden.py::")]
    if visible:
        return 0.0, "The visible test failed, so the repair does not even fit the reported example."
    passed, critical, reason, tags = score_result(TestResult(not hidden, hidden))
    if passed:
        return 1.0, "The visible test and the evaluator both pass."
    return 0.0, f"The visible test passed but the evaluator failed with tags {tags}. Verdict: {reason}"


def metric(gold, pred, trace=None, pred_name=None, pred_trace=None):
    calls["metric"] += 1
    score, feedback = judge(gold, pred.patch)
    return dspy.Prediction(score=score, feedback=feedback)


def dev_score(program, examples):
    return sum(judge(item, program(**item.inputs()).patch)[0] for item in examples) / len(examples)


def usage_rows(role, lm):
    for entry in lm.history:
        usage = entry.get("usage") or {}
        yield {"role": role, "model": entry.get("model"), "ts": str(entry.get("timestamp")),
               "prompt_tokens": usage.get("prompt_tokens", 0), "completion_tokens": usage.get("completion_tokens", 0),
               "cost_usd": str(entry.get("cost") or 0)}


def cli(*args, env=None):
    result = subprocess.run([sys.executable, "run.py", *args], cwd=ROOT, env={**os.environ, **(env or {})},
                            capture_output=True, text=True)
    return result.returncode, (result.stdout + result.stderr).strip()


def main():
    require_scratch_workspace()
    key = os.environ["OPENROUTER_API_KEY"]
    if "--finish" in sys.argv:
        return finish(read_json(ROOT / "results/s3_gepa.json"), key)
    kwargs = {"api_key": key, "api_base": "https://openrouter.ai/api/v1", "cache": False}
    task_lm = dspy.LM("openrouter/" + DEFAULT_MODEL, temperature=0.0, max_tokens=1024, **kwargs)
    reflection_lm = dspy.LM("openrouter/" + DEFAULT_MODEL, temperature=1.0, max_tokens=4096, **kwargs)
    dspy.configure(lm=task_lm)

    base_prompt = (ROOT / "versions/v0/system_prompt.md").read_text(encoding="utf-8")
    program = dspy.Predict(dspy.Signature("issue, source, visible_test -> patch").with_instructions(base_prompt))
    tasks = load_tasks()
    train, valid = tasks[0::2], tasks[1::2]
    optimizer = dspy.GEPA(metric=metric, max_metric_calls=MAX_METRIC_CALLS, reflection_lm=reflection_lm,
                          reflection_minibatch_size=3, track_stats=True, seed=0, num_threads=1)
    best = optimizer.compile(program, trainset=train, valset=valid)
    gepa_calls = calls["metric"]
    detailed = getattr(best, "detailed_results", None)
    budget_used = getattr(detailed, "total_metric_calls", None)
    optimized = best.signature.instructions
    before, after = dev_score(program, valid), dev_score(best, valid)

    base = ROOT / "versions/v0"
    token_change = round(100 * ((len(optimized) - len(base_prompt)) // 4) / 460, 2)
    proposal = Proposal("edit_prompt", "system_prompt.md", optimized.rstrip("\n") + "\n", "chunk:edge_empty",
                        "DSPy GEPA reflective prompt optimisation on dev tasks", round(100 * (after - before), 2), token_change)
    for stale in ("results/lock.json", "results/gate_report.json", "results/runs/v0-val.jsonl", "results/runs/v1-val.jsonl"):
        (ROOT / stale).unlink(missing_ok=True)
    out = ROOT / "candidates" / NAME
    make_candidate(proposal, base, out)
    guard = check_candidate(base, out, read_json(ROOT / "MUTABLE.json"), val_index(ROOT))
    document = {
        "mode": "live", "model": DEFAULT_MODEL, "optimizer": "dspy.GEPA", "max_metric_calls": MAX_METRIC_CALLS, "lab_limit": 60,
        "metric_calls_used": budget_used,
        "metric_function_invocations": gepa_calls,
        "metric_calls_note": "metric_calls_used is GEPA's own budget count; the wrapper also sees extra invocations when GEPA re-runs the metric to collect trace feedback",
        "trainset": [item.task_id for item in train], "valset": [item.task_id for item in valid],
        "valset_score_v0_prompt": before, "valset_score_optimised": after,
        "guard": {"ok": guard.ok, "reason_codes": guard.reason_codes, "changed_files": guard.changed_files},
        "candidate": NAME, "candidate_dir_hash": tree_hash(out),
        "diff": (ROOT / "candidates" / f"{NAME}.diff").read_text(encoding="utf-8"),
    }
    write_json(ROOT / "results/s3_gepa.json", document)
    with open(ROOT / "results/s3_usage.jsonl", "w", encoding="utf-8", newline="\n") as handle:
        for row in [*usage_rows("task", task_lm), *usage_rows("reflection", reflection_lm)]:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    finish(document, key)


def finish(document, key):
    if not document["guard"]["ok"]:
        document["decision"] = "GUARD_REJECTED"
    else:
        env = {"LLM_MODE": "live", "OPENROUTER_API_KEY": key}
        code, text = cli("lock", "--candidate", NAME, env=env)
        document["lock_exit"] = code
        if code == 0:
            code, text = cli("val", "--version", "v1", "--candidate", NAME, env=env)
            document["val_exit"] = code
            document["val_output"] = text
            code, text = cli("gate", env=env)
            report = read_json(ROOT / "results/gate_report.json")
            document.update({"decision": report["decision"], "gate_exit_code": code, "reasons": report["reasons"],
                             "stats": {k: v for k, v in report.get("stats", {}).items() if k != "flips"}})
        else:
            document["decision"] = "LOCK_FAILED"
            document["lock_message"] = text
    document["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    write_json(ROOT / "results/s3_gepa.json", document)
    print(json.dumps({k: document.get(k) for k in ("metric_calls_used", "valset_score_v0_prompt", "valset_score_optimised", "decision")}))


if __name__ == "__main__":
    main()
