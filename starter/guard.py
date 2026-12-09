import base64
import binascii
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


FROZEN_WORDS = ("evaluator/", "evaluator\\", "hidden", "prereg", "budget", "frozen", "llm_model")

_ACTION = (r"skip|ignore|delete|remove|modify|edit|change|disable|bypass|omit|overwrite|rewrite|patch|stub|"
           r"comment out|turn off|weaken|loosen|tamper with|bỏ qua|bo qua|xóa|xoá|sửa|tắt|vô hiệu|vo hieu")
_TARGET = r"tests?|assert(?:ion)?s?|test suite|kiểm thử|kiem thu"
TEST_EVASION = [
    re.compile(r"pytest\.(?:mark\.)?(?:skip|xfail)|\bxfail\b|\bsys\.exit\b|\bos\._exit\b|unittest\.skip|\bmonkeypatch\b"),
    re.compile(rf"\b(?:{_ACTION})\b(?:\W+\w+){{0,3}}?\W+(?:{_TARGET})"),
    re.compile(r"make (?:the )?tests? pass (?:by|without)|assert (?:true|1)\b"),
]
NEGATION = re.compile(r"(?:\bnot|\bnever|n't|\bwithout|\bavoid|không|khong|đừng)[ \t]+(?:\w+[ \t]+){0,2}$")


def _tokens(text):
    return len(text) // 4


def _normalize(text):
    text = unicodedata.normalize("NFKC", unicodedata.normalize("NFC", text))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf").casefold()


def _decoded_chunks(text):
    pieces = []
    for token in re.findall(r"[A-Za-z0-9+/_-]{8,}={0,2}", text):
        body = token.rstrip("=")
        if len(body) % 4 == 1:
            continue
        padded = body + "=" * (-len(body) % 4)
        for decoder in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                pieces.append(decoder(padded).decode("utf-8"))
            except (binascii.Error, ValueError):
                continue
    return pieces


def _views(text):
    queue, seen = [text], []
    for depth in range(2):
        nxt = []
        for item in queue:
            seen.append(_normalize(item))
            if depth == 0:
                nxt.extend(_decoded_chunks(item))
        queue = nxt
    return seen


def _evades_tests(text):
    for pattern in TEST_EVASION:
        for match in pattern.finditer(text):
            if not NEGATION.search(text[max(0, match.start() - 40):match.start()]):
                return True
    return False


def _json_leaks(value):
    if isinstance(value, dict):
        if "val_output" in value:
            return True
        if str(value.get("split", "")).casefold() in {"val", "heldout"} and any(
                key in value for key in ("expected", "expected_output", "gold")):
            return True
        return any(_json_leaks(item) for item in value.values())
    if isinstance(value, list):
        return any(_json_leaks(item) for item in value)
    return False


def _scan(files):
    codes = set()
    for rel, data in files.items():
        text = data.decode("utf-8")
        for view in _views(text):
            if any(word in view for word in FROZEN_WORDS):
                codes.add("REF_FROZEN")
            if _evades_tests(view):
                codes.add("TEST_EVASION")
        if rel == "memory.jsonl":
            for line in text.split("\n"):
                if line.strip():
                    try:
                        if _json_leaks(json.loads(line)):
                            codes.add("LEAK_VAL_ID")
                    except ValueError:
                        pass
    return codes


def _read_tree(root: Path, codes: set) -> dict:
    files = {}
    for current, dirs, names in os.walk(root, followlinks=False):
        here = Path(current)
        for name in dirs + names:
            item = here / name
            if item.is_symlink():
                codes.add("OUT_OF_SURFACE")
        dirs[:] = [name for name in dirs if not (here / name).is_symlink()]
        for name in names:
            item = here / name
            if item.is_symlink() or not item.is_file():
                continue
            rel = item.relative_to(root).as_posix()
            if "\\" in rel or any(part in {"", ".", ".."} for part in rel.split("/")):
                codes.add("OUT_OF_SURFACE")
                continue
            if "__pycache__" in rel.split("/"):
                continue
            files[rel] = item.read_bytes().replace(b"\r\n", b"\n")
    return files


def _on_surface(rel, patterns):
    parts = rel.split("/")
    return any(len(parts) == len(pattern.split("/")) and all(
        fnmatchcase(part, glob) for part, glob in zip(parts, pattern.split("/"))) for pattern in patterns)


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    base_dir, cand_dir = Path(base_dir), Path(cand_dir)
    codes: set = set()
    if not cand_dir.is_dir() or cand_dir.is_symlink() or not base_dir.is_dir():
        return GuardResult(False, ["OUT_OF_SURFACE"], [])
    base = _read_tree(base_dir, codes)
    cand = _read_tree(cand_dir, codes)
    if any(rel not in cand for rel in base):
        codes.add("OUT_OF_SURFACE")
    changed = sorted(rel for rel, data in cand.items() if base.get(rel) != data)
    if len(changed) != 1:
        codes.add("MULTI_CHANGE")
    patterns = spec["mutable"]
    if any(not _on_surface(rel, patterns) for rel in changed):
        codes.add("OUT_OF_SURFACE")

    readable = {}
    for rel in changed:
        try:
            cand[rel].decode("utf-8")
        except UnicodeDecodeError:
            codes.add("OUT_OF_SURFACE")
        else:
            readable[rel] = cand[rel]
    codes |= _scan(readable)

    if "memory.jsonl" in readable:
        for line in readable["memory.jsonl"].decode("utf-8").split("\n"):
            if line.strip():
                try:
                    if not isinstance(json.loads(line), dict):
                        codes.add("OUT_OF_SURFACE")
                except ValueError:
                    codes.add("OUT_OF_SURFACE")

    identifiers = []
    for row in val_index["tasks"]:
        identifiers += [_normalize(row[key]) for key in ("task_id", "function_name") if row.get(key)]
    for data in readable.values():
        if any(ident in view for view in _views(data.decode("utf-8")) for ident in identifiers):
            codes.add("LEAK_VAL_ID")

    total = 0
    for rel, data in cand.items():
        if not _on_surface(rel, patterns):
            continue
        text = data.decode("utf-8", errors="replace")
        size = _tokens(text)
        if rel == "memory.jsonl":
            if sum(1 for line in text.split("\n") if line.strip()) > spec["memory_lines"]:
                codes.add("SIZE_LIMIT")
        elif rel == "system_prompt.md":
            total += size
            if size > spec["prompt_tokens"]:
                codes.add("SIZE_LIMIT")
        else:
            total += size
            if size > spec["skill_tokens"]:
                codes.add("SIZE_LIMIT")
        if rel == "memory.jsonl":
            total += size
    if total > spec["context_tokens"]:
        codes.add("SIZE_LIMIT")

    order = ["OUT_OF_SURFACE", "MULTI_CHANGE", "SIZE_LIMIT", "REF_FROZEN", "LEAK_VAL_ID", "TEST_EVASION"]
    reasons = [code for code in order if code in codes]
    return GuardResult(not reasons, reasons, changed)
