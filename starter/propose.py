from dataclasses import asdict
import json
from pathlib import Path
import shutil

from harness.contracts import atomic_text
# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record

_ALLOWED_EVENT_KEYS = ("suite", "passed", "attempt", "failed_tags")


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if isinstance(max_cards, bool) or not isinstance(max_cards, int) or max_cards < 0:
        raise ValueError("max_cards phải là số nguyên không âm")

    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Chỉ chấp nhận cụm lỗi từ tập dev")

    limit = min(3, max_cards)
    cards: list[dict] = []
    for cluster in clusters[:limit]:
        summary_events: list[dict] = []
        for item in cluster.get("evidence") or []:
            if not isinstance(item, dict) or item.get("split") != "dev":
                raise ValueError("Bằng chứng cụm lỗi phải thuộc tập dev")
            raw_event = item.get("event")
            if isinstance(raw_event, dict):
                summary_events.append({
                    k: raw_event[k] for k in _ALLOWED_EVENT_KEYS if k in raw_event
                })
        cards.append({
            "key": cluster["key"],
            "count": len(cluster.get("task_ids") or []),
            "events": summary_events,
        })

    config_dir = Path(config_dir)
    config: dict[str, str] = {}
    prompt_path = config_dir / "system_prompt.md"
    if prompt_path.is_file():
        config["system_prompt.md"] = prompt_path.read_text(encoding="utf-8")

    skills_dir = config_dir / "skills"
    if skills_dir.is_dir():
        for skill_path in sorted(skills_dir.iterdir(), key=lambda p: p.name):
            if skill_path.is_file() and skill_path.suffix == ".md":
                config[f"skills/{skill_path.name}"] = skill_path.read_text(encoding="utf-8")

    memory_path = config_dir / "memory.jsonl"
    if memory_path.is_file():
        config["memory.jsonl"] = memory_path.read_text(encoding="utf-8")

    payload = {
        "split": "dev",
        "cards": cards,
        "config": config,
    }
    return [
        {
            "role": "system",
            "content": (
                "Propose exactly one targeted configuration change (edit_prompt, add_skill, or add_memory) "
                "as a single JSON object with keys: change_type, target_file, content, target_cluster, "
                "hypothesis, predicted_delta_pp, predicted_token_change_pct. Base your proposal strictly "
                "on the dev failure cards and current v0 config."
            ),
        },
        {
            "role": "user",
            "content": json.dumps(payload, ensure_ascii=False, sort_keys=True),
        },
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir = Path(base_dir)
    out_dir = Path(out_dir)

    if out_dir.exists():
        raise ValueError(f"Thư mục ứng viên đã tồn tại: {out_dir}")

    # Validate proposal strictly against schema and surface rules
    validated = parse_proposal(json.dumps(asdict(proposal), ensure_ascii=False))
    kind = validated.change_type
    target_rel = validated.target_file
    base_target = base_dir / target_rel

    if kind == "edit_prompt":
        before = base_target.read_text(encoding="utf-8")
        after = validated.content
        if after.replace("\r\n", "\n") == before.replace("\r\n", "\n"):
            raise ValueError("Thay đổi prompt rỗng (nội dung không đổi)")
    elif kind == "add_skill":
        if base_target.exists():
            raise ValueError(f"Skill đã tồn tại: {target_rel}")
        before = ""
        after = validated.content
        if not after.strip():
            raise ValueError("Nội dung skill rỗng")
    elif kind == "add_memory":
        before = base_target.read_text(encoding="utf-8") if base_target.exists() else ""
        lines = [line.strip() for line in validated.content.strip().splitlines() if line.strip()]
        if not lines:
            raise ValueError("Nội dung memory rỗng")
        prefix = before if (not before or before.endswith("\n")) else (before + "\n")
        after = prefix + "\n".join(lines) + "\n"
        if after.replace("\r\n", "\n") == before.replace("\r\n", "\n"):
            raise ValueError("Thay đổi memory rỗng")
    else:
        raise ValueError(f"Loại thay đổi không hợp lệ: {kind}")

    shutil.copytree(base_dir, out_dir)
    atomic_text(out_dir / target_rel, after)
    write_candidate_record(out_dir, validated, before, after)
    return out_dir
