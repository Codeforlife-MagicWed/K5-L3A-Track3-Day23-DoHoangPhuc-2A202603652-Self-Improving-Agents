from dataclasses import dataclass
import json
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


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    text = Path(path).read_text(encoding="utf-8")
    rows: list[dict] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        obj = json.loads(stripped)
        if not isinstance(obj, dict):
            raise ValueError("Mỗi dòng trace phải là một JSON object")
        if obj.get("split") != "dev":
            raise SplitError(f"Chỉ chấp nhận split dev, nhận được: {obj.get('split')!r}")
        rows.append(obj)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if isinstance(min_size, bool) or not isinstance(min_size, int) or min_size < 1:
        raise ValueError("min_size phải là số nguyên >= 1")

    grouped_tasks: dict[str, set[str]] = {}
    grouped_evidence: dict[str, list[dict]] = {}
    seen_evidence: dict[str, set[tuple[str, str]]] = {}

    for row in rows:
        if not isinstance(row, dict) or row.get("split") != "dev":
            raise SplitError(
                f"Chỉ chấp nhận split dev, nhận được: {row.get('split') if isinstance(row, dict) else row!r}"
            )
        if row.get("passed", False):
            continue
        family = row.get("family")
        failed_tags = row.get("failed_tags") or []
        task_id = row.get("task_id")
        if not family or not task_id:
            continue
        tag = failed_tags[0] if failed_tags else "unknown"
        key = f"{family}:{tag}"

        grouped_tasks.setdefault(key, set()).add(task_id)
        ev_list = grouped_evidence.setdefault(key, [])
        ev_seen = seen_evidence.setdefault(key, set())
        for event in row.get("events") or []:
            if isinstance(event, dict) and event.get("type") == "test_result":
                sig = (task_id, json.dumps(event, sort_keys=True, ensure_ascii=False))
                if sig not in ev_seen:
                    ev_seen.add(sig)
                    ev_list.append({
                        "task_id": task_id,
                        "split": "dev",
                        "event": event,
                    })

    clusters: list[Cluster] = []
    for key, task_set in grouped_tasks.items():
        task_ids = sorted(task_set)
        evidence = sorted(
            grouped_evidence.get(key, []),
            key=lambda item: (
                item["task_id"],
                str(item["event"].get("suite", "")),
                int(item["event"].get("attempt") or 0),
            ),
        )
        if len(task_ids) >= min_size and len(evidence) >= 2:
            clusters.append(Cluster(
                key=key,
                task_ids=task_ids,
                evidence=evidence,
                hypothesis="",
                split="dev",
            ))

    clusters.sort(key=lambda c: (-len(c.task_ids), c.key))
    return clusters
