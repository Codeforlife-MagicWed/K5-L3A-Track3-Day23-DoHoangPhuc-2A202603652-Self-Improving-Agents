# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | Mode `mock` (offline, 0 USD), model `qwen/qwen3-coder-30b-a3b-instruct`, `seed=2311`, chạy trong `.venv` (Python 3.12.3, WSL Ubuntu). |
| Lý do chọn ngưỡng trước val | Chọn `min_net_gain=4` (+10 pp trên 40 cặp val) để mức cải thiện đủ rõ; `max_broken=2` để chặn hồi quy lan rộng; `max_protected_broken=0` và `max_critical=0` để bảo vệ các tác vụ trọng yếu và độ ổn định; `max_token_increase_pct=20` để tránh nhồi context quá dài; `require_significance=false` với `alpha=0.10` (vẫn báo cáo p-value và CI 90%); `smoke_required=3` đảm bảo 3/3 smoke trước khi đổi ACTIVE. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không (`used_example: false`, `edited_by_human: false`). Ứng viên `v1` được tạo hoàn toàn từ `starter/propose.py` và `submission/idea.json` dựa trên bằng chứng `dev`. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | ed0f875c42ac24bc7abd655010a2bfd16d8a4fcf29ab92acb3eed294f22cc1d8 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15.0 pp |
| Dự đoán Δtoken | 10.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 17 / 9 / 3 / 11 |
| Hồi quy protected | 0 |
| Δpass | 15,00 pp |
| McNemar exact p | 0,1460 |
| Khoảng tin cậy 90 % | 0,00 đến 30,00 pp |
| Δtoken | 19,09 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Cả 3 câu thêm vào `system_prompt.md` đều rút từ `tasks/dev/*/issue.md` và trace `v0-dev.jsonl` (nơi `v0` qua `visible` nhưng trượt `evaluator` ở 3 họ chưa có hướng dẫn biên trong `v0`): (1) Câu về `chunk` dựa trên `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf` (tag `edge_empty`: cần giữ batch lẻ cuối và từ chối đầu vào rỗng/size <= 0); (2) Câu về `dedupe` dựa trên `dev-dedupe-0ca8583033`, `dev-dedupe-8b4a15e2ea`, `dev-dedupe-d3da4beb4a` (tag `edge_order`: giữ thứ tự gặp đầu tiên, hỗ trợ phần tử list, reverse và bỏ sentinel); (3) Câu về `moving_average` dựa trên `dev-moving-average-67f4d2b7bd`, `dev-moving-average-e03ee8f35c`, `dev-moving-average-fb26dc304b` (tag `edge_window`: từ chối window <= 0 và window > độ dài đầu vào kể cả rỗng). |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định: **REJECT** (mã thoát `1`, giữ `ACTIVE = v0`). Lý do vi phạm duy nhất: số bài bị làm hỏng `c = 3` vượt ngưỡng `max_broken = 2`. Các ngưỡng còn lại đều đạt: tăng ròng `b - c = 6 >= min_net_gain = 4`, `c_protected = 0 <= max_protected_broken = 0`, `critical = 0 <= max_critical = 0`, `Δtoken = +19,09 % <= max_token_increase_pct = 20 %` (`require_significance = false` nên không áp `alpha = 0,10`). |
| Δpass và Δtoken: dự đoán so với đo thật | `Δpass`: dự đoán `+15.0 pp`, đo thật `+15,00 pp` (20/40 → 26/40, chênh lệch `0,00 pp`, khớp chính xác dự đoán). `Δtoken`: dự đoán `+10.0 %`, đo thật `+19,09 %` (từ `466,55` lên `555,60` token/tác vụ, cao hơn dự đoán `9,09` điểm phần trăm do gộp hướng dẫn cho cả 3 họ lỗi vào prompt làm tăng độ dài prompt nền nhiều hơn ước tính, tiến sát trần `20 %`). |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Tổng 12 bài flip trên 40 cặp val: `b = 9` cải thiện gồm 5 bài `chunk` (`val-chunk-09ac7d7dec`, `val-chunk-0cb759c88b`, `val-chunk-3877a78313`, `val-chunk-89d0ae5397` [protected], `val-chunk-aca6163b3d`), 1 bài `normalize_name` (`val-normalize-name-9e8f1ddaab`), 1 bài `paginate` (`val-paginate-2f5a39369a`), 1 bài `parse_ts` (`val-parse-ts-8ddd7cdd5c`), 1 bài `round_money` (`val-round-money-a9c0827bec`). Hồi quy `c = 3` (đều không phải protected, `c_protected = 0`) gồm: `val-normalize-name-95239f00a4` (`normalize_name`), `val-paginate-cc75e65985` (`paginate`), và `val-round-money-8efec29567` (`round_money`). Điều này cho thấy bổ sung quá nhiều quy tắc cùng lúc giúp sửa triệt để `chunk` nhưng gây tác dụng phụ làm hỏng 3 bài thuộc các họ đã có hướng dẫn sẵn trong `v0`. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập `val` chỉ có `n = 40` cặp nên độ bất định lớn: dù `Δpass = +15,00 pp`, khoảng tin cậy bootstrap 90% trải rộng `[0,00; 30,00] pp` (chạm 0) và `p = 0,1460` chưa đủ mạnh nếu bật kiểm định `alpha = 0,10`. Ngoài ra, nếu liên tục thử nhiều ứng viên rồi chọn bản có điểm `val` cao nhất sẽ phát sinh thiên lệch chọn lọc (selection bias / winner's curse), khiến điểm `val` lạc quan hơn chất lượng thật trên dữ liệu mới. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** (giảng viên sẽ đo trên tập held-out sau mốc `FREEZE.json` cho cả `v0` và ứng viên `v1` đã khóa, bất kể `ACTIVE` là `v0`). |
| Bước tiếp theo và cách kiểm chứng | Vì Gate là **REJECT**, giữ nguyên `ACTIVE = v0` trên workspace nộp bài. Ở vòng thử nghiệm tiếp theo (trên bản sao sạch sau `CP2` với cùng `PREREG.json`), nên thu gọn thay đổi chỉ tập trung vào đúng 1 cụm trọng tâm (ví dụ `chunk:edge_empty` hoặc viết ngắn gọn hơn để giảm nhiễu sang `normalize_name`/`paginate`/`round_money`) nhằm vừa duy trì `b - c >= 4`, vừa hạ `c <= 2` và giảm `Δtoken` xuống dưới `10 %`; sau đó khóa `CP3` trước khi đo ghép cặp lại trên `val` và kiểm chứng chéo trên tập độc lập (`val_b`/held-out). |
