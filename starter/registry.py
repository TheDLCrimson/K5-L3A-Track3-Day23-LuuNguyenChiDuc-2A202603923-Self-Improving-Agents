import shutil
import tempfile
from pathlib import Path

from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label, snapshot
from tools import lock as candidate_lock


def _blocked_unless(condition, message):
    if not condition:
        raise ReleaseBlocked(message)


def _read(path, message):
    try:
        return read_json(path)
    except (OSError, ValueError) as exc:
        raise ReleaseBlocked(message) from exc


def release(version: str, gate_report: Path, lock: Path, approve: bool) -> dict:
    _blocked_unless(approve is True, "Release cần người chạy duyệt tường minh")
    _blocked_unless(version == "v1", "Chỉ release được v1")
    lock = Path(lock)
    workspace = lock.parent.parent
    registry = workspace / "versions"
    try:
        locked = candidate_lock.verify(workspace, lock)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ReleaseBlocked(f"Khóa ứng viên hoặc PREREG không còn khớp: {exc}") from exc
    report = _read(gate_report, "Không đọc được biên bản gate")
    _blocked_unless(isinstance(report, dict) and report.get("decision") == "ACCEPT" and report.get("exit_code") == 0,
                    "Gate chưa ACCEPT")
    _blocked_unless(report.get("lock_hash") == file_hash(lock), "Biên bản gate không thuộc khóa này")
    _blocked_unless(report.get("cand_hash") == locked.get("cand_hash")
                    and report.get("prereg_hash") == locked.get("prereg_hash"),
                    "Biên bản gate khác ứng viên hoặc PREREG đã khóa")

    candidate = candidate_lock.candidate_path(workspace, locked["candidate"])
    with tempfile.TemporaryDirectory() as folder:
        staged = Path(folder) / "v1"
        shutil.copytree(candidate, staged, ignore=shutil.ignore_patterns("__pycache__"))
        state = read_json(staged / "state.json")
        state["memory_sha256"] = file_hash(staged / "memory.jsonl")
        write_json(staged / "state.json", state)
        result = smoke(staged, workspace)
        _blocked_unless(smoke_label(result) == "3/3", f"Smoke {smoke_label(result)} chưa đạt 3/3")
        target = registry / "v1"
        created = not target.exists()
        if not created:
            _blocked_unless(tree_hash(target) == tree_hash(staged), "versions/v1 đã có nhưng khác ứng viên đã khóa")
        try:
            if created:
                shutil.copytree(staged, target)
            snapshot_hash = tree_hash(target)
            write_json(registry / "v1.sha256.json", {"snapshot_hash": snapshot_hash})
            atomic_text(registry / "ACTIVE", "v1\n")
        except BaseException:
            if created:
                shutil.rmtree(target, ignore_errors=True)
                (registry / "v1.sha256.json").unlink(missing_ok=True)
            raise
    return {"active": "v1", "smoke": smoke_label(result), "snapshot_hash": snapshot_hash}


def rollback(to: str, registry_dir: Path) -> dict:
    registry_dir = Path(registry_dir)
    path, state = snapshot(registry_dir, to)
    result = smoke(path)
    _blocked_unless(smoke_label(result) == "3/3", f"Smoke {smoke_label(result)} chưa đạt 3/3")
    pointer = registry_dir / "ACTIVE"
    if not pointer.is_file() or pointer.read_text(encoding="utf-8").strip() != to:
        atomic_text(pointer, to + "\n")
    path, state = snapshot(registry_dir, to)
    return {"active": to, "smoke": smoke_label(result),
            "state_restored": pointer.read_text(encoding="utf-8").strip() == to,
            "state_sha256": file_hash(path / "state.json"), "memory_sha256": state["memory_sha256"]}
