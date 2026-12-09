import math

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    if not isinstance(base, list) or not isinstance(cand, list) or not isinstance(lock, dict):
        raise EvidenceError("Đầu vào bằng chứng không hợp lệ")

    tasks = lock.get("tasks")
    if not isinstance(tasks, dict) or not tasks:
        raise EvidenceError("Khóa thiếu danh sách tác vụ val")

    required_lock_keys = ("base_hash", "cand_hash", "evaluator_hash", "budget_hash", "lock_hash")
    if any(not isinstance(lock.get(k), str) or not lock.get(k) for k in required_lock_keys):
        raise EvidenceError("Khóa thiếu mã băm kiểm chứng")

    def parse_branch(rows: list[dict], expected_version: str, expected_config_hash: str) -> dict[str, TraceRow]:
        by_id: dict[str, TraceRow] = {}
        for raw in rows:
            if not isinstance(raw, dict):
                raise EvidenceError("Dòng trace không phải đối tượng JSON")
            try:
                tr = TraceRow.from_dict(raw)
            except Exception as exc:
                raise EvidenceError(f"Dòng trace sai schema: {exc}") from exc

            if tr.task_id in by_id:
                raise EvidenceError(f"Trùng task_id trong nhánh {expected_version}: {tr.task_id}")
            if tr.task_id not in tasks:
                raise EvidenceError(f"task_id ngoài danh sách khóa: {tr.task_id}")
            if tr.split != "val":
                raise EvidenceError(f"Sai split: {tr.split}")
            if tr.version != expected_version:
                raise EvidenceError(f"Sai version: cần {expected_version}, nhận {tr.version}")
            if tr.config_hash != expected_config_hash:
                raise EvidenceError(f"Sai config_hash ở nhánh {expected_version}")

            meta = tasks[tr.task_id]
            if tr.task_hash != meta.get("sha256"):
                raise EvidenceError(f"Sai task_hash cho {tr.task_id}")
            if tr.family != meta.get("family"):
                raise EvidenceError(f"Sai family cho {tr.task_id}")
            if tr.protected != meta.get("protected"):
                raise EvidenceError(f"Sai cờ protected cho {tr.task_id}")
            if tr.evaluator_hash != lock["evaluator_hash"]:
                raise EvidenceError("Sai evaluator_hash")
            if tr.budget_hash != lock["budget_hash"]:
                raise EvidenceError("Sai budget_hash")
            if tr.lock_hash != lock["lock_hash"]:
                raise EvidenceError("Sai lock_hash")

            call_ids = tr.usage.get("call_ids")
            if (
                not isinstance(call_ids, list)
                or not (1 <= len(call_ids) <= 3)
                or any(not isinstance(cid, str) or not cid for cid in call_ids)
                or len(set(call_ids)) != len(call_ids)
            ):
                raise EvidenceError(f"usage.call_ids không hợp lệ ở {tr.task_id}")

            by_id[tr.task_id] = tr

        if set(by_id.keys()) != set(tasks.keys()):
            raise EvidenceError(f"Nhánh {expected_version} thiếu tác vụ so với khóa")
        return by_id

    base_map = parse_branch(base, "v0", lock["base_hash"])
    cand_map = parse_branch(cand, "v1", lock["cand_hash"])

    sorted_ids = sorted(tasks.keys())
    first = base_map[sorted_ids[0]]
    shared = (first.mode, first.model, first.seed, first.run_id)

    for i, tid in enumerate(sorted_ids):
        b_row = base_map[tid]
        c_row = cand_map[tid]
        if (b_row.mode, b_row.model, b_row.seed, b_row.run_id) != shared:
            raise EvidenceError(f"Không đồng nhất (mode, model, seed, run_id) ở v0/{tid}")
        if (c_row.mode, c_row.model, c_row.seed, c_row.run_id) != shared:
            raise EvidenceError(f"Không đồng nhất (mode, model, seed, run_id) ở v1/{tid}")

        expected_b_order = 2 * i if i % 2 == 0 else 2 * i + 1
        expected_c_order = 2 * i + 1 if i % 2 == 0 else 2 * i
        if b_row.pair_order != expected_b_order or c_row.pair_order != expected_c_order:
            raise EvidenceError(f"Sai pair_order ở cặp {i} ({tid})")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    base_map = {row["task_id"]: row for row in base}
    cand_map = {row["task_id"]: row for row in cand}
    n11 = b = c = n00 = c_protected = 0
    flips: list[dict] = []

    for tid in sorted(base_map.keys()):
        p0 = bool(base_map[tid]["passed"])
        p1 = bool(cand_map[tid]["passed"])
        is_prot = tid in protected
        if p0 and p1:
            n11 += 1
        elif not p0 and p1:
            b += 1
            flips.append({
                "task_id": tid,
                "family": base_map[tid]["family"],
                "direction": "b",
                "protected": is_prot,
            })
        elif p0 and not p1:
            c += 1
            if is_prot:
                c_protected += 1
            flips.append({
                "task_id": tid,
                "family": base_map[tid]["family"],
                "direction": "c",
                "protected": is_prot,
            })
        else:
            n00 += 1

    return {
        "n11": n11,
        "b": b,
        "c": c,
        "n00": n00,
        "c_protected": c_protected,
        "flips": flips,
    }


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if isinstance(b, bool) or isinstance(c, bool) or not isinstance(b, int) or not isinstance(c, int) or b < 0 or c < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(m, i) for i in range(k + 1)) / (1 << m)
    return min(1.0, 2.0 * tail)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons: list[str] = []
    net_gain = stats["b"] - stats["c"]

    if net_gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng b - c = {net_gain} thấp hơn ngưỡng min_net_gain = {prereg['min_net_gain']}")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {stats['c']} vượt ngưỡng max_broken = {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(
            f"Số bài protected bị làm hỏng c_protected = {stats['c_protected']} vượt ngưỡng max_protected_broken = {prereg['max_protected_broken']}"
        )
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Số lỗi nghiêm trọng critical = {stats['critical']} vượt ngưỡng max_critical = {prereg['max_critical']}")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(
            f"Tăng token {stats['token_increase_pct']:.2f}% vượt ngưỡng max_token_increase_pct = {prereg['max_token_increase_pct']}%"
        )
    if prereg.get("require_significance", False) and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"Giá trị p = {stats['p_value']:.4f} vượt ngưỡng alpha = {prereg['alpha']}")

    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []
