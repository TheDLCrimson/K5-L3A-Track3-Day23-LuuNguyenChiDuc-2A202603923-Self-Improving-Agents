import json
import re
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata.
from harness.proposals import Proposal, parse_proposal, write_candidate_record

SYSTEM = (
    "You improve a bugfix agent by changing exactly one of its instruction files. "
    "You receive recurring failure cards from dev runs and the current configuration. "
    "Answer with one JSON object and nothing else, with exactly these keys: change_type "
    "(edit_prompt, add_skill or add_memory), target_file (system_prompt.md, skills/<name>.md or memory.jsonl), "
    "content, target_cluster (a card key), hypothesis, predicted_delta_pp (number), "
    "predicted_token_change_pct (number). Ground every sentence in the cards. Keep additions short."
)
EVENT_KEYS = ("suite", "passed", "attempt", "failed_tags")


def _card(cluster):
    events = [{key: event[key] for key in EVENT_KEYS if key in event}
              for item in cluster.get("evidence", []) for event in [item.get("event", {})]]
    return {"key": cluster["key"], "count": len(cluster["task_ids"]), "events": events}


def _config(config_dir: Path):
    paths = [config_dir / "system_prompt.md", *sorted((config_dir / "skills").glob("*.md")), config_dir / "memory.jsonl"]
    return {path.relative_to(config_dir).as_posix(): path.read_text(encoding="utf-8")
            for path in paths if path.is_file()}


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    if type(max_cards) is not int:
        raise ValueError("max_cards phải là số nguyên")
    for cluster in clusters:
        if cluster.get("split") != "dev" or any(item.get("split") != "dev" for item in cluster.get("evidence", [])):
            raise ValueError("Proposer chỉ nhận cụm và bằng chứng của split dev")
    cards = [_card(cluster) for cluster in clusters[:max(0, min(3, max_cards))]]
    payload = {"split": "dev", "cards": cards, "config": _config(Path(config_dir))}
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, sort_keys=True)}]


def _write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    kind, target = proposal.change_type, proposal.target_file
    allowed = {"edit_prompt": target == "system_prompt.md", "add_memory": target == "memory.jsonl",
               "add_skill": re.fullmatch(r"skills/[\w-]+\.md", target) is not None}
    if not allowed.get(kind):
        raise ValueError("Loại thay đổi và tệp đích không khớp")
    if out_dir.exists():
        raise ValueError("Thư mục ứng viên đã tồn tại")
    source = base_dir / target
    if kind == "add_skill":
        if source.exists():
            raise ValueError("Skill đã tồn tại")
        before, after = "", proposal.content
    else:
        before = source.read_bytes().decode("utf-8") if source.exists() else ""
        if kind == "edit_prompt":
            after = proposal.content
        else:
            after = before + ("\n" if before and not before.endswith("\n") else "") + proposal.content.strip("\n") + "\n"
    if after == before:
        raise ValueError("Thay đổi rỗng")
    try:
        shutil.copytree(base_dir, out_dir, ignore=shutil.ignore_patterns("__pycache__"))
        _write(out_dir / target, after)
        write_candidate_record(out_dir, proposal, before, after)
    except BaseException:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    return out_dir
