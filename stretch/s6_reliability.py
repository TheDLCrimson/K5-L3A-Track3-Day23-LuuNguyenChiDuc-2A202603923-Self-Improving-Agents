"""S6: pass@3 and pass^3 of v0 on val from three runs, plus the weekly drift alert series.

    python stretch/s6_reliability.py run OUT.json          # one val run of v0 in this workspace
    python stretch/s6_reliability.py aggregate A.json B.json C.json
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, read_json, require_scratch_workspace, run_split, tokens, write_json
from harness.llm import LabLLM

from tools.drift_series import alerts, reliability


def main():
    require_scratch_workspace()
    action = sys.argv[1]
    if action == "run":
        rows = run_split("val", ROOT / "versions/v0", "v0", "s6-run")
        write_json(Path(sys.argv[2]), {"mode": LabLLM(ROOT).mode, "model": rows[0]["model"], "seed": rows[0]["seed"],
                                       "config_hash": rows[0]["config_hash"], "tokens": tokens(rows),
                                       "passed": {row["task_id"]: row["passed"] for row in rows}})
        print(sum(row["passed"] for row in rows), "/", len(rows))
    else:
        runs = [read_json(Path(path)) for path in sys.argv[2:]]
        ids = sorted(runs[0]["passed"])
        matrix = [[run["passed"][task] for run in runs] for task in ids]
        unstable = [task for task, row in zip(ids, matrix) if any(row) and not all(row)]
        key = lambda run: (run["mode"], run["model"], run["seed"], run["config_hash"])
        document = {
            "mode": runs[0]["mode"], "model": runs[0]["model"], "split": "val", "config": "versions/v0", "n": len(ids),
            "run_conditions": "each run in a fresh workspace with an empty .cache/llm, same v0 config, model and seed",
            "same_conditions": len({key(run) for run in runs}) == 1,
            "pass_per_run": [sum(run["passed"].values()) for run in runs],
            **{name: round(value, 4) for name, value in reliability(matrix).items()},
            "unstable_tasks": unstable, "weekly_alerts": alerts(),
            "weekly_alerts_note": "the 94, 91, 84, 79 percent series is the lab's illustrative one, not measured here",
        }
        key_name = "results/s6_reliability.json"
        target = ROOT / key_name
        merged = read_json(target) if target.exists() else {}
        merged[document["mode"]] = document
        write_json(target, merged)
        print(json.dumps({k: document[k] for k in ("mode", "pass_per_run", "pass_at_k", "pass_all_k", "unstable_tasks")}))


if __name__ == "__main__":
    main()
