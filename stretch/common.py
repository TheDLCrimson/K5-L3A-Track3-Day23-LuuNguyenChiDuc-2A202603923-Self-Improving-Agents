import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from harness.agent import run_task
from harness.contracts import read_json, tree_hash, write_json
from harness.llm import LabLLM


def require_scratch_workspace():
    if (ROOT / ".git").exists():
        raise SystemExit("Chạy trong bản sao workspace không có .git để không ghi vào bằng chứng core.")


def run_split(split, config, label, run_id):
    llm = LabLLM(ROOT)
    rows = [run_task(path, Path(config), label, llm, run_id)
            for path in sorted((ROOT / "tasks" / split).iterdir()) if path.is_dir()]
    return rows


def tokens(rows):
    return sum(row["usage"]["prompt_tokens"] + row["usage"]["completion_tokens"] for row in rows)


def paired(base, cand):
    after = {row["task_id"]: row["passed"] for row in cand}
    b = [row["task_id"] for row in base if not row["passed"] and after[row["task_id"]]]
    c = [row["task_id"] for row in base if row["passed"] and not after[row["task_id"]]]
    return b, c
