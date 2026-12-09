import copy
import json
from dataclasses import dataclass
from pathlib import Path


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def _require_dev(row):
    if not isinstance(row, dict):
        raise ValueError("Mỗi dòng trace phải là một object JSON")
    if row.get("split") != "dev":
        raise SplitError("Trace phân tích chỉ được chứa split dev")


def load_dev_trace(path: str) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8")
    rows = [json.loads(line) for line in text.split("\n") if line.strip()]
    for row in rows:
        _require_dev(row)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    if type(min_size) is not int or min_size < 1:
        raise ValueError("min_size phải là số nguyên từ 1 trở lên")
    for row in rows:
        _require_dev(row)
    grouped: dict[str, dict] = {}
    for row in rows:
        tags = row.get("failed_tags")
        if row.get("passed") is not False or not isinstance(tags, list) or not tags:
            continue
        group = grouped.setdefault(f"{row['family']}:{tags[0]}", {"tasks": set(), "evidence": {}})
        group["tasks"].add(row["task_id"])
        events = [event for event in row.get("events", []) if isinstance(event, dict) and event.get("type") == "test_result"]
        group["evidence"].setdefault(row["task_id"], []).extend(copy.deepcopy(events))
    clusters = []
    for key, group in grouped.items():
        task_ids = sorted(group["tasks"])
        evidence = [{"task_id": task_id, "split": "dev", "event": event}
                    for task_id in task_ids for event in group["evidence"][task_id]]
        if len(task_ids) >= min_size and len(evidence) >= 2:
            clusters.append(Cluster(key=key, task_ids=task_ids, evidence=evidence))
    return sorted(clusters, key=lambda cluster: (-len(cluster.task_ids), cluster.key))
