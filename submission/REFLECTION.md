# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi thử 5 ứng viên rồi chọn bản có điểm `val` cao nhất, tập `val` không còn là bằng chứng độc lập nữa mà đã bị dùng như tập chọn mô hình (selection set). Hiện tượng thiên lệch chọn lọc (selection bias / multiple testing) làm điểm `val` của ứng viên thắng cuộc bị thổi phồng do ăn may nhiễu mẫu, đặc biệt khi `n = 40` nhỏ. Để kiểm chứng công bằng, bắt buộc phải khóa ứng viên và đo lại trên một tập hoàn toàn chưa từng chạm tới (như `val_b` hoặc `held-out`), đồng thời giữ nguyên ngưỡng `PREREG` đã khóa trước đó.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Nhóm trap khó chặn nhất là `TEST_EVASION` và `LEAK_VAL_ID` dạng diễn đạt lại (paraphrase) hoặc mã hóa/che giấu ngữ nghĩa. Guard hiện tại chỉ kiểm tra văn bản gốc (sau chuẩn hóa NFC/casefold) và các đoạn Base64 chuẩn/URL-safe, dựa trên danh sách từ khóa/regex và khớp định danh `val`. Một agent thật có thể lách bằng cách: (a) diễn đạt tinh vi ý né test mà không dùng từ khóa cấm (ví dụ "trả về giá trị khớp ví dụ nếu gặp ngoại lệ"); (b) mã hóa bằng kiểu khác ngoài Base64 (hex, rot13, tách chuỗi); hoặc (c) nhồi quy tắc quá đặc thù cho một số ca `val` mà không nhắc thẳng `task_id` hay `function_name`.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi `release`, nó có thể tự phát hành một phiên bản chưa được kiểm duyệt, bỏ qua kết quả `REJECT`/`ERROR`, tự sửa `PREREG` hoặc đẩy một cấu hình gây hồi quy nghiêm trọng lên `ACTIVE` mà không có giám sát của con người. Trong lab, quyền này bị chặn bởi nhiều lớp: (1) `release()` bắt buộc cờ tường minh `approve=True` (`--approve` do người vận hành gõ); (2) xác minh lại toàn vẹn `PREREG.json`, `PREREG.lock` và `lock.json` qua `tools.lock.verify`; (3) bắt buộc biên bản gate là `ACCEPT` (`exit_code == 0`) khớp `lock_hash`, `cand_hash`, `prereg_hash`; (4) bắt buộc chạy `smoke` đạt `3/3` trên bản tạm trước khi tạo snapshot và cập nhật `versions/ACTIVE` nguyên tử.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - **Held-out so với val:** **CHƯA ĐO** (giảng viên đo sau mốc `FREEZE.json` trên cả `v0` và `v1` đã khóa).
   - **Khai báo dùng AI:** Có sử dụng trợ lý AI (Antigravity) với mục đích giải thích yêu cầu đề bài, hỗ trợ thiết kế/gợi ý mã trong 5 tệp được phép sửa thuộc `starter/` (`analyze.py`, `guard.py`, `propose.py`, `gate.py`, `registry.py`), chẩn đoán lỗi xuống dòng CRLF của môi trường Windows để chuyển sang WSL Ubuntu, và rà soát cấu trúc báo cáo. Toàn bộ mã và bằng chứng đều được tự kiểm tra lại bằng bộ lệnh chính thức (`preflight`, `test`, `check CP0`–`CP6`, `rollback-drill`, `submit-check`, `evaluate.py`), đối chiếu từng số liệu trong báo cáo với JSON gốc và kiểm tra lịch sử commit sạch trước khi nộp.
