# Rà soát phản hồi Gemini trên 13 bài C++

Ngày 07/12/2026. Model: gemini-3.1-flash-lite.

[Kết quả nhận diện lần đầu](evaluation_report.md) và [dữ liệu lần đầu](evaluation_results.json) giữ nguyên phản hồi HTTP 503 ở ca Hybrid bài đúng. [Lần thử lại](hybrid_retry.json) nhận được phản hồi, xác nhận ca mẫu tính tổng đã đạt và không cần sửa mã.

## Cách chấm

Đối chiếu nội dung phản hồi với mã nguồn và chấm thủ công hai tiêu chí, mỗi tiêu chí một điểm. **Nguyên nhân** đạt khi giải thích đúng cơ chế của lỗi chính hoặc phân tích đúng ca hợp lệ. **Bước xử lý** đạt khi phần văn bản lưu được nêu thay đổi cụ thể, có hiệu lực với lỗi chính, hoặc xác nhận có căn cứ rằng ca hợp lệ có thể giữ nguyên.

Phần chấm dựa trên đoạn phản hồi tối đa 500 ký tự mà benchmark lưu lại. Dấu hỏi biểu thị phần hướng sửa bị cắt hoặc chỉ còn chỉ dẫn chung. Số liệu dựa trên một lượt rà soát theo các tiêu chí trên. Bảng này dành cho văn bản sinh bởi hai chế độ có LLM. Benchmark lưu tóm tắt Rule-only mà không kèm chuỗi gợi ý và bằng chứng hiển thị trên giao diện.

| Chế độ | Phản hồi có sẵn | Nguyên nhân được giải thích đúng | Bước xử lý cụ thể thấy trong dữ liệu |
|---|---:|---:|---:|
| LLM-only | 13/13 | 13/13 | 4/13 |
| Hybrid lần đầu | 12/13 | 12/12 | 9/12 |
| Hybrid, tính thêm ca thử lại | 13/13 | 13/13 | 10/13 |

| Ca | Nguyên nhân chính | Bước LLM-only | Bước Hybrid lần đầu |
|---|---|---|---|
| off_by_one_01 | Lượt cuối truy cập a[5] | — | Dùng cận trên loại trừ kích thước mảng |
| off_by_one_02 | Bỏ qua arr[0] và truy cập arr[4] | — | ? |
| null_deref_01 | Ghi qua con trỏ null | — | Trỏ vào đối tượng hợp lệ trước khi ghi |
| memory_leak_01 | Cấp phát mảng động mà thiếu giải phóng | Dùng delete[] a | Dùng delete[] a |
| missing_return_01 | Hàm add không trả kết quả | — | Thêm return c |
| array_oob_01 | Cận i <= 5 cho phép truy cập a[5] | — | Đổi thành i < 5 |
| infinite_loop_01 | Biến i không đổi trong thân vòng lặp | — | Tăng i trong thân vòng lặp |
| use_after_free_01 | Dùng p sau delete p | — | In trước khi gọi delete p |
| recursion_no_progress_01 | Đệ quy giai thừa thiếu điều kiện dừng | Thêm điều kiện dừng tại 0 hoặc 1 | Thêm if (n <= 1) return 1 |
| correct_sum_01 | Phạm vi duyệt đúng và ca mẫu đạt | Giữ mã hiện tại | Không có phản hồi do HTTP 503 |
| bubble_sort_oob_01 | j + 1 chạm n ở lượt cuối | — | ? |
| binary_search_wrong_01 | Biên right không thu hẹp khi left == right | Đổi thành right = mid - 1 | ? |
| factorial_rec_missing_return_01 | Nhánh đệ quy tính kết quả rồi thoát mà chưa trả về | — | Thêm return result |

Ba ca LLM-only lệch nhãn chấm nhưng vẫn giải thích đúng nguyên nhân chính. Ca tìm kiếm nhị phân còn có nhận xét sai rằng mid = n / 2 tự nó dẫn đến truy cập ngoài mảng. Sửa nhánh right = mid giúp xử lý ca thử đã cho. Để xử lý cả trường hợp khóa lớn hơn phần tử cuối, cần khởi tạo right = n - 1.

Một số phản hồi Hybrid mô tả hậu quả của hành vi không xác định quá chắc chắn. Ca con trỏ null khẳng định sẽ có segmentation fault. Ca rò rỉ mảng động mô tả bộ nhớ không được trả cho hệ điều hành, trong khi vấn đề cần sửa là chương trình chưa giải phóng mảng trước khi thoát.

Bộ benchmark có 12 bài lỗi và một bài đúng. Cần thêm ca hợp lệ để đo tỷ lệ báo nhầm chính xác hơn.
