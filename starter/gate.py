from math import comb

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def _rows(rows, label):
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise EvidenceError(f"Trace {label} phải là danh sách object")
    parsed = []
    for row in rows:
        try:
            parsed.append(TraceRow.from_dict(row))
        except (TypeError, ValueError, KeyError) as exc:
            raise EvidenceError(f"Trace {label} sai hợp đồng: {exc}") from exc
    return parsed


def _fail(message):
    raise EvidenceError(message)


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    tasks = lock.get("tasks") if isinstance(lock, dict) else None
    if not isinstance(tasks, dict) or not tasks:
        _fail("Khóa thiếu bản đồ tác vụ")
    for key in ("lock_hash", "base_hash", "cand_hash", "evaluator_hash", "budget_hash"):
        if not isinstance(lock.get(key), str) or not lock[key]:
            _fail(f"Khóa thiếu {key}")
    branches = {"v0": (_rows(base, "v0"), lock["base_hash"]), "v1": (_rows(cand, "v1"), lock["cand_hash"])}
    expected_ids = set(tasks)
    identity = set()
    order = {}
    for version, (rows, config_hash) in branches.items():
        ids = [row.task_id for row in rows]
        if len(ids) != len(set(ids)):
            _fail(f"Nhánh {version} có task_id trùng")
        if set(ids) != expected_ids:
            _fail(f"Nhánh {version} thiếu hoặc thừa task_id so với khóa ({len(set(ids) & expected_ids)}/{len(expected_ids)})")
        for row in rows:
            entry = tasks[row.task_id]
            if row.split != "val" or row.version != version:
                _fail(f"Sai split hoặc version ở {row.task_id}")
            if row.config_hash != config_hash:
                _fail(f"config_hash của nhánh {version} không khớp khóa ({row.task_id})")
            if (row.task_hash != entry.get("sha256") or row.family != entry.get("family")
                    or row.protected != entry.get("protected")):
                _fail(f"Metadata tác vụ không khớp khóa ({row.task_id})")
            if (row.evaluator_hash != lock["evaluator_hash"] or row.budget_hash != lock["budget_hash"]
                    or row.lock_hash != lock["lock_hash"]):
                _fail(f"Hash evaluator, budget hoặc lock không khớp ({row.task_id})")
            calls = row.usage.get("call_ids")
            if (not isinstance(calls, list) or not 1 <= len(calls) <= 3
                    or not all(isinstance(call, str) and call for call in calls) or len(set(calls)) != len(calls)):
                _fail(f"usage.call_ids không hợp lệ ({row.task_id})")
            identity.add((row.mode, row.model, row.seed, row.run_id))
            order[(version, row.task_id)] = row.pair_order
    if len(identity) != 1:
        _fail("Hai nhánh phải cùng mode, model, seed và run_id")
    for index, task_id in enumerate(sorted(expected_ids)):
        first, second = 2 * index, 2 * index + 1
        want = {"v0": first, "v1": second} if index % 2 == 0 else {"v1": first, "v0": second}
        for version in ("v0", "v1"):
            got = order[(version, task_id)]
            if type(got) is not int or got != want[version]:
                _fail(f"pair_order sai ở {task_id} ({version})")


def paired_table(base, cand, protected: set[str]) -> dict:
    before = {row["task_id"]: row for row in base}
    after = {row["task_id"]: row for row in cand}
    if len(before) != len(base) or len(after) != len(cand) or set(before) != set(after):
        raise EvidenceError("Hai nhánh không ghép cặp được theo task_id")
    n11 = n00 = b = c = c_protected = 0
    flips = []
    for task_id in sorted(before):
        was, now = bool(before[task_id]["passed"]), bool(after[task_id]["passed"])
        if was and now:
            n11 += 1
        elif not was and not now:
            n00 += 1
        else:
            direction = "b" if now else "c"
            b += direction == "b"
            c += direction == "c"
            c_protected += direction == "c" and task_id in protected
            flips.append({"task_id": task_id, "family": before[task_id].get("family"),
                          "direction": direction, "protected": task_id in protected})
    return {"n11": n11, "b": b, "c": c, "n00": n00, "c_protected": c_protected, "flips": flips}


def mcnemar_exact(b: int, c: int) -> float:
    if any(type(value) is not int or value < 0 for value in (b, c)):
        raise ValueError("b và c phải là số nguyên không âm")
    total = b + c
    if total == 0:
        return 1.0
    tail = sum(comb(total, i) for i in range(min(b, c) + 1))
    return min(1.0, 2 * tail / 2 ** total)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    reasons = []
    gain = stats["b"] - stats["c"]
    if gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng b - c = {gain} thấp hơn ngưỡng {prereg['min_net_gain']}")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {stats['c']} vượt ngưỡng {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(f"Bài protected bị làm hỏng {stats['c_protected']} vượt ngưỡng {prereg['max_protected_broken']}")
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Lỗi nghiêm trọng {stats['critical']} vượt ngưỡng {prereg['max_critical']}")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"] + 1e-9:
        reasons.append(f"Token tăng {stats['token_increase_pct']:.2f} % vượt ngưỡng {prereg['max_token_increase_pct']} %")
    if prereg["require_significance"] and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"McNemar p = {stats['p_value']:.4f} lớn hơn alpha {prereg['alpha']}")
    return ("REJECT", reasons) if reasons else ("ACCEPT", [])
