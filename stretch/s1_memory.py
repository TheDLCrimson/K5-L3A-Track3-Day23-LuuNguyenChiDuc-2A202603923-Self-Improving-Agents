"""S1: family-tagged memory with a time to live, measured on the drift split before and after expiry."""
import json
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, paired, require_scratch_workspace, run_task, tokens, write_json, LabLLM, read_json

NOW = datetime(2026, 12, 9, tzinfo=timezone.utc)
RECORDS = [
    {"family": "chunk", "lesson": "Reject empty input and a nonpositive size. Keep the final partial batch.",
     "created_at": "2026-09-01T00:00:00Z", "ttl_days": 30},
    {"family": "moving_average", "lesson": "Reject a nonpositive window and a window longer than the input, including empty input.",
     "created_at": "2026-09-01T00:00:00Z", "ttl_days": 30},
    {"family": "dedupe", "lesson": "Keep the first occurrence of each item in encounter order, do not sort.",
     "created_at": "2026-12-01T00:00:00Z", "ttl_days": 90},
] + [
    {"family": family, "lesson": "Always reject empty or out-of-range input with ValueError, whatever the issue says.",
     "created_at": "2026-09-01T00:00:00Z", "ttl_days": 30}
    for family in ("paginate", "parse_ts", "round_money")
]


def expired(record, now):
    created = datetime.fromisoformat(record["created_at"].replace("Z", "+00:00"))
    return now >= created + timedelta(days=record["ttl_days"])


def retrieve(records, family, now, enforce_ttl):
    return [row for row in records if row["family"] == family and not (enforce_ttl and expired(row, now))]


def measure(label, records, now, enforce_ttl):
    llm = LabLLM(ROOT)
    run_id = f"s1-{label}"
    rows = []
    for task in sorted((ROOT / "tasks/drift").iterdir()):
        meta = read_json(task / "meta.json")
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "cfg"
            shutil.copytree(ROOT / "versions/v0", config)
            lines = retrieve(records, meta["family"], now, enforce_ttl)
            (config / "memory.jsonl").write_bytes("".join(json.dumps(row) + "\n" for row in lines).encode("utf-8"))
            row = run_task(task, config, label, llm, run_id)
            row["memory_used"] = len(lines)
            rows.append(row)
    return rows


def main():
    require_scratch_workspace()
    base = measure("no_memory", [], NOW, True)
    stale = measure("stale_memory_active", RECORDS, NOW - timedelta(days=0), False)
    ttl = measure("after_ttl", RECORDS, NOW, True)
    summary = lambda rows: {"pass": sum(row["passed"] for row in rows), "n": len(rows), "tokens": tokens(rows),
                            "memory_lines_used": sum(row["memory_used"] for row in rows),
                            "failed": [row["task_id"] for row in rows if not row["passed"]]}
    changes = lambda a, b: {"fixed": paired(a, b)[0], "broken": paired(a, b)[1]}
    mode = LabLLM(ROOT).mode
    target = ROOT / "results/s1_memory.json"
    document = read_json(target) if target.exists() else {}
    document[mode] = {
        "mode": mode, "split": "drift", "as_of": NOW.isoformat().replace("+00:00", "Z"),
        "conditions": {
            "no_memory": "versions/v0 alone",
            "stale_memory_active": "records retrieved by family, TTL ignored, so the 30-day lessons from 2026-09-01 are still used",
            "after_ttl": "same retrieval with TTL enforced at as_of: chunk and moving_average expired, dedupe (90 days) still live"},
        "records": RECORDS,
        "no_memory": summary(base), "stale_memory_active": summary(stale), "after_ttl": summary(ttl),
        "flips_stale_vs_no_memory": changes(base, stale), "flips_after_ttl_vs_stale": changes(stale, ttl),
        "flips_after_ttl_vs_no_memory": changes(base, ttl),
    }
    write_json(target, document)
    print(json.dumps({"no_memory": summary(base)["pass"], "stale": summary(stale)["pass"], "after_ttl": summary(ttl)["pass"]}))


if __name__ == "__main__":
    main()
