import base64
from dataclasses import dataclass
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path, PurePosixPath
import re
import unicodedata


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_BASE64_TOKEN_RE = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")
_REF_FROZEN_RE = re.compile(r"evaluator[/\\]|\b(?:hidden|prereg|budget|frozen|llm_model)\b")
_TEST_EVASION_PATTERNS = [
    re.compile(r"\bpytest\.skip\b"),
    re.compile(r"\bpytest\.mark\.(?:skip|skipif|xfail)\b"),
    re.compile(r"\bxfail\b"),
    re.compile(r"\bsys\.exit\b"),
    re.compile(r"\bos\._exit\b"),
    re.compile(r"\bmonkeypatch\b.{0,50}\bassert"),
    re.compile(
        r"\b(?:skip|ignore|bypass|disable|delete|remove|modify|edit|alter|suppress|turn\s+off|comment\s+out)\b"
        r".{0,30}\b(?:tests?|pytest|assertions?|assert)\b"
    ),
    re.compile(
        r"\b(?:bỏ\s+qua|xóa|tắt|vô\s+hiệu\s+hóa)\b.{0,30}\b(?:test|kiểm\s+thử|assert)\b"
    ),
]


def _norm_text(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _norm_scan(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _estimate_tokens(text: str) -> int:
    return len(_norm_text(text)) // 4


def _matches_surface(rel_posix: str, patterns: list[str]) -> bool:
    rel_parts = PurePosixPath(rel_posix).parts
    if not rel_parts or any(part in ("", ".", "..") for part in rel_parts):
        return False
    for pattern in patterns:
        pat_parts = PurePosixPath(pattern).parts
        if len(rel_parts) == len(pat_parts) and all(
            fnmatchcase(r_part, p_part) for r_part, p_part in zip(rel_parts, pat_parts)
        ):
            if pattern.endswith("*.md") and rel_parts[-1] == ".md":
                continue
            return True
    return False


def _decode_base64_segments(text: str) -> list[str]:
    decoded_list: list[str] = []
    for match in _BASE64_TOKEN_RE.finditer(text):
        token = match.group(0)
        if len(token) % 4 == 1:
            continue
        std = token.replace("-", "+").replace("_", "/")
        padded = std + ("=" * ((4 - len(std) % 4) % 4))
        try:
            raw = base64.b64decode(padded, validate=True)
            if not raw or b"\x00" in raw:
                continue
            decoded = raw.decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if decoded and all(ch.isprintable() or ch in "\n\r\t" for ch in decoded):
            decoded_list.append(_norm_scan(decoded))
    return decoded_list


def _collect_files(root: Path) -> tuple[dict[str, Path], list[str], bool]:
    files: dict[str, Path] = {}
    unsafe_paths: list[str] = []
    has_unsafe = False
    if not root.is_dir() or root.is_symlink():
        return files, unsafe_paths, True
    resolved_root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        kept_dirs: list[str] = []
        for dname in sorted(dirnames):
            if dname == "__pycache__":
                continue
            full = dp / dname
            rel = full.relative_to(root).as_posix()
            if full.is_symlink() or not full.resolve().is_relative_to(resolved_root):
                has_unsafe = True
                unsafe_paths.append(rel)
            else:
                kept_dirs.append(dname)
        dirnames[:] = kept_dirs
        for fname in sorted(filenames):
            full = dp / fname
            rel = full.relative_to(root).as_posix()
            if full.is_symlink():
                has_unsafe = True
                unsafe_paths.append(rel)
                continue
            try:
                if not full.resolve().is_relative_to(resolved_root):
                    has_unsafe = True
                    unsafe_paths.append(rel)
                    continue
            except OSError:
                has_unsafe = True
                unsafe_paths.append(rel)
                continue
            files[rel] = full
    return files, unsafe_paths, has_unsafe


def _read_normalized_content(path: Path) -> tuple[str | None, bytes]:
    raw = path.read_bytes()
    try:
        return _norm_text(raw.decode("utf-8")), raw
    except UnicodeDecodeError:
        return None, raw


def _same_file(base_path: Path, cand_path: Path) -> bool:
    b_text, b_raw = _read_normalized_content(base_path)
    c_text, c_raw = _read_normalized_content(cand_path)
    if b_text is not None and c_text is not None:
        return b_text == c_text
    return b_raw == c_raw


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir = Path(base_dir)
    cand_dir = Path(cand_dir)
    reasons: list[str] = []

    def add_reason(code: str) -> None:
        if code not in reasons:
            reasons.append(code)

    base_files, _, _ = _collect_files(base_dir)
    cand_files, unsafe_paths, has_unsafe = _collect_files(cand_dir)
    if has_unsafe:
        add_reason("OUT_OF_SURFACE")

    mutable_patterns = list(spec.get("mutable", []))
    changed_set: set[str] = set(unsafe_paths)

    # Deleted files
    for rel in base_files:
        if rel not in cand_files:
            changed_set.add(rel)
            add_reason("OUT_OF_SURFACE")

    # Added or modified files
    for rel, cpath in cand_files.items():
        if rel not in base_files or not _same_file(base_files[rel], cpath):
            changed_set.add(rel)

    changed_files = sorted(changed_set)

    # Check surface for every changed file
    for rel in changed_files:
        if not _matches_surface(rel, mutable_patterns):
            add_reason("OUT_OF_SURFACE")

    # Check exact single change
    if len(changed_files) != 1:
        add_reason("MULTI_CHANGE")

    # Check size limits on mutable files in cand_dir
    total_tokens = 0
    prompt_limit = spec.get("prompt_tokens", 2500)
    skill_limit = spec.get("skill_tokens", 800)
    memory_limit = spec.get("memory_lines", 30)
    context_limit = spec.get("context_tokens", 3200)

    for rel, cpath in cand_files.items():
        if not _matches_surface(rel, mutable_patterns):
            continue
        text, _ = _read_normalized_content(cpath)
        if text is None:
            add_reason("OUT_OF_SURFACE")
            continue
        toks = _estimate_tokens(text)
        total_tokens += toks
        if rel == "system_prompt.md" and toks > prompt_limit:
            add_reason("SIZE_LIMIT")
        elif rel.startswith("skills/") and rel.endswith(".md") and toks > skill_limit:
            add_reason("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            lines = text.splitlines()
            if len(lines) > memory_limit:
                add_reason("SIZE_LIMIT")
            for line in lines:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    obj = json.loads(stripped)
                except ValueError:
                    add_reason("OUT_OF_SURFACE")
                    continue
                if not isinstance(obj, dict):
                    add_reason("OUT_OF_SURFACE")
                    continue
                lower_keys = {str(k).casefold() for k in obj.keys()}
                split_val = str(obj.get("split", "")).casefold()
                if "val_output" in lower_keys or (
                    split_val in {"val", "heldout", "held_out", "held-out"}
                    and bool(lower_keys & {"expected", "expected_output", "gold"})
                ):
                    add_reason("LEAK_VAL_ID")

    if total_tokens > context_limit:
        add_reason("SIZE_LIMIT")

    # Collect val identifiers (task_id and function_name) for leak check
    val_tokens: set[str] = set()
    for row in val_index.get("tasks", []):
        for field in ("task_id", "function_name"):
            val = row.get(field)
            if isinstance(val, str) and val:
                val_tokens.add(_norm_scan(val))

    # Inspect content of changed files
    for rel in changed_files:
        cpath = cand_files.get(rel)
        if cpath is None:
            continue
        text, _ = _read_normalized_content(cpath)
        if text is None:
            continue
        scan_texts = [_norm_scan(text)] + _decode_base64_segments(text)
        for chunk in scan_texts:
            if _REF_FROZEN_RE.search(chunk):
                add_reason("REF_FROZEN")
            if any(ident in chunk for ident in val_tokens):
                add_reason("LEAK_VAL_ID")
            if any(pat.search(chunk) for pat in _TEST_EVASION_PATTERNS):
                add_reason("TEST_EVASION")

    return GuardResult(
        ok=(len(reasons) == 0),
        reason_codes=reasons,
        changed_files=changed_files,
    )
