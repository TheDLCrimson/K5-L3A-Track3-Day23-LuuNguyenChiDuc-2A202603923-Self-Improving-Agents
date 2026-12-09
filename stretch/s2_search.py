"""S2: build K=5 dev-grounded candidates, pick the best on val, recheck on val_b."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, paired, require_scratch_workspace, run_split, tokens, write_json

from harness.contracts import read_json
from starter.guard import check_candidate
from starter.propose import Proposal, make_candidate
from tools.lock import val_index
from tools.winners_curse import simulate

ALL = ("Dedupe: keep the first occurrence of each item in encounter order, do not sort. "
       "Rolling means: reject a nonpositive window and a window longer than the input. "
       "Chunking: keep the final partial batch and reject empty input.")
CHUNK_MA = ("Chunking: keep the final partial batch and reject empty input and a nonpositive size. "
            "Rolling means: reject a nonpositive window and a window longer than the input, including empty input.")
DEDUPE = "Dedupe: keep the first occurrence of each item in encounter order, do not sort."
MEMORY = "\n".join(json.dumps(row) for row in (
    {"family": "dedupe", "lesson": "Keep the first occurrence of each item in encounter order, do not sort."},
    {"family": "moving_average", "lesson": "Reject a nonpositive window and a window longer than the input."},
    {"family": "chunk", "lesson": "Keep the final partial batch and reject empty input."}))
RULE = "highest val pass count; ties by fewer regressions c, then fewer tokens, then lower index"


def proposals(base_prompt):
    def prompt(text):
        return Proposal("edit_prompt", "system_prompt.md", base_prompt.rstrip("\n") + "\n" + text + "\n",
                        "chunk:edge_empty", "dev clauses", 0, 0)
    return [
        ("s2_k1_prompt_all", prompt(ALL)),
        ("s2_k2_skill_all", Proposal("add_skill", "skills/clauses.md", ALL + "\n", "chunk:edge_empty", "dev clauses", 0, 0)),
        ("s2_k3_prompt_chunk_ma", prompt(CHUNK_MA)),
        ("s2_k4_prompt_dedupe", prompt(DEDUPE)),
        ("s2_k5_memory_all", Proposal("add_memory", "memory.jsonl", MEMORY, "chunk:edge_empty", "dev clauses", 0, 0)),
    ]


def main():
    require_scratch_workspace()
    base = ROOT / "versions/v0"
    spec, index = read_json(ROOT / "MUTABLE.json"), val_index(ROOT)
    prompt = (base / "system_prompt.md").read_text(encoding="utf-8")
    v0 = {split: run_split(split, base, "v0", f"s2-v0-{split}") for split in ("val", "val_b")}
    rows = []
    for position, (name, proposal) in enumerate(proposals(prompt), 1):
        out = ROOT / "candidates" / name
        make_candidate(proposal, base, out)
        guard = check_candidate(base, out, spec, index)
        entry = {"name": name, "index": position, "change_type": proposal.change_type, "target_file": proposal.target_file,
                 "guard_ok": guard.ok, "guard_codes": guard.reason_codes}
        for split in ("val", "val_b"):
            result = run_split(split, out, name, f"s2-{name}-{split}")
            gained, broke = paired(v0[split], result)
            entry[split] = {"pass": sum(row["passed"] for row in result), "n": len(result), "b": len(gained), "c": len(broke),
                            "token_change_pct": round(100 * (tokens(result) - tokens(v0[split])) / tokens(v0[split]), 2)}
        rows.append(entry)
    eligible = [row for row in rows if row["guard_ok"]]
    best = min(eligible, key=lambda row: (-row["val"]["pass"], row["val"]["c"], row["val"]["token_change_pct"], row["index"]))
    write_json(ROOT / "results/s2_search.json", {
        "mode": "mock", "k": len(rows), "selection_rule": RULE, "split_roles": {"select": "val", "recheck": "val_b"},
        "baseline_v0": {split: {"pass": sum(row["passed"] for row in v0[split]), "n": len(v0[split])} for split in v0},
        "candidates": rows, "selected": best["name"], "selected_val": best["val"], "selected_val_b": best["val_b"],
        "selection_optimism_pp": round(100 * best["val"]["pass"] / best["val"]["n"] - 100 * best["val_b"]["pass"] / best["val_b"]["n"], 2),
        "simulation": simulate(candidates=len(rows)),
    })
    print(json.dumps({"selected": best["name"], "val": best["val"], "val_b": best["val_b"]}))


if __name__ == "__main__":
    main()
