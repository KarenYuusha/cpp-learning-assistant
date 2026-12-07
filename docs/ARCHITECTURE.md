# Kiến trúc C++ Learning Assistant

## Luồng xử lý một bài nộp

1. Giao diện gửi đề bài, mã C/C++ và ca thử đến `POST /diagnose`. Bài từ kho có mã bài. Trình duyệt gửi thêm định danh hồ sơ và định danh lượt nộp cho những bài này.
2. **GradingAgent** dùng trình chạy cục bộ để biên dịch và thực thi ca thử. Kết quả chấm lưu trạng thái cùng đầu ra mong đợi và thực tế khi có.
3. **DiagnosisAgent** hợp nhất bằng chứng của trình biên dịch, phân tích tĩnh và trình chạy. Kho tri thức ánh xạ bằng chứng sang luật. Bộ xếp hạng chọn lỗi chính và nhóm lỗi theo vị trí, giữ các lỗi độc lập thành từng mục.
4. **TutorOrchestrator** lưu tiến độ theo chủ đề và xây chuỗi gợi ý từ bằng chứng của từng lỗi. **LearningPathAgent** dùng chẩn đoán, ca mẫu và mức độ thành thạo để đề xuất ôn hoặc chuyển bài trong nhánh Mảng.
5. Khi người học chọn LLM, Hybrid gửi mã, kết quả chấm và bằng chứng để lấy phản hồi có cấu trúc. Chat nhiều lượt gắn với bài đã chấm và sử dụng chẩn đoán của lượt đó khi trả lời câu hỏi về lỗi.

Bộ phân tích khoảng kiểm tra các vòng lặp và biểu thức chỉ số thuộc phạm vi được hỗ trợ. Khi suy ra được chỉ số, hệ thống đối chiếu với vùng nhớ đã cấp phát. Với ca mẫu bài tính tổng mảng, hệ thống còn phân biệt trường hợp truy cập hợp lệ trong vùng nhớ nhưng duyệt thừa dữ liệu đề yêu cầu. Khi có đầu ra sai mà chưa đủ bằng chứng, hệ thống để nguyên nhân ở trạng thái chưa xác định.

## Kho tri thức

| Thành phần | Vị trí | Công dụng |
|---|---|---|
| Khái niệm | `concepts/` | Khái niệm, kiến thức tiên quyết và quan hệ để dựng bản đồ theo chẩn đoán |
| Lỗi và luật | `bugs/` và `diagnostic/` | Định nghĩa lỗi cùng luật nhận diện bằng chứng |
| Giải thích và hướng sửa | `explanation/` và `repairs/` | Mẫu giải thích và cách sửa theo lỗi |
| Bài tập | `diagnostic_pipeline/exercise_knowledge_base.py` và `problems/` | Kho bài mẫu, ca thử và liên kết với thuật toán |

Launcher cục bộ dùng kho luật trong bộ nhớ theo mặc định. Bản đồ khái niệm đọc dữ liệu ontology xuất ra CSV và hiển thị các quan hệ liên quan. Neo4j là cấu hình tùy chọn. Giao diện hiện trình bày bản đồ dưới dạng danh sách quan hệ.

Kết quả `POST /diagnose` còn có `learning_graph` với tối đa 30 node và các cạnh liên quan đến bằng chứng, lỗi và concept của lượt chấm. Mỗi node có `source_id` là ID ổn định trong ontology. Giao diện hiển thị kết quả này dưới mục **Đồ thị tri thức của lượt chẩn đoán**.

Trong Hybrid, model nhận nguồn quan sát `EV-*` trước và tối đa 30 quan hệ đồ thị `KG-*` sau. Mức gợi ý lấy từ hồ sơ trước lượt chấm. API trả `feedback_sources` cho các ID hợp lệ xuất hiện trong phản hồi. Người đọc có thể mở **Nguồn được trích dẫn** để đối chiếu. Khi model lỗi hoặc thiếu trích dẫn hợp lệ, ứng dụng hiển thị giải thích theo luật. Kiểm tra ID xác nhận nguồn có trong ngữ cảnh đã gửi và không đánh giá nội dung lập luận của model.

## Dữ liệu người học

- SQLite giữ mức độ thành thạo theo chủ đề, kết quả nộp, mã lỗi và mức gợi ý đã xem. Báo cáo năng lực dùng ca mẫu đối chiếu được gần nhất của mỗi bài để tổng hợp bằng chứng theo kỹ năng.
- Với bài trong kho và bài tự soạn có định danh hồ sơ, ứng dụng ghi lượt nộp, lỗi có bằng chứng và mức gợi ý ban đầu vào Neo4j. Bài tự soạn có thể tra bằng `Submission.client_submission_id`. Quan hệ `FOR_PROBLEM` và cập nhật mastery theo ca mẫu áp dụng cho bài trong kho. Mỗi thuật toán của bài kho là một concept được đánh giá, dùng lại node `Algorithm` hiện có. `GET /learner/graph-profile` nhận header `X-Learner-ID` để đọc tiến độ này. Cấu hình không dùng Neo4j giữ dữ liệu đồ thị trong bộ nhớ tiến trình.
- Trình duyệt giữ mã hồ sơ cục bộ. Hộp thoại hồ sơ tải dữ liệu theo mã này. Xem [phạm vi bảo vệ dữ liệu](../SECURITY.md) trước khi dùng ngoài máy cá nhân.
- Chat giữ tối đa sáu lượt hỏi đáp gần nhất làm ngữ cảnh trong bộ nhớ của server. Khi bật Gemini, mã nguồn, ngữ cảnh chẩn đoán và câu hỏi chat được gửi đến Gemini.
- Báo cáo offline truy vấn SQLite ở chế độ chỉ đọc. Bản xuất thường có dữ liệu học tập, vì vậy hãy lưu ngoài thư mục Git.

## Chế độ chẩn đoán và đánh giá

Giao diện có ba chế độ. **Rule-only** chạy ca thử và áp dụng luật. **Hybrid** dùng cùng luồng chấm bài và thêm phản hồi của model có nguồn. **LLM-only** trên web chỉ gửi đề và mã nguồn cho model. Chế độ này không thực thi ca thử, không truy vấn đồ thị và không cập nhật hồ sơ người học.

| Chế độ | Chạy ca thử và dùng luật | Phản hồi |
|---|---|---|
| Rule-only | Có | Gợi ý dựa trên dữ liệu và mẫu có sẵn |
| LLM-only | Chạy qua benchmark với mã nguồn và đặc tả ca thử | Đề xuất nhãn lỗi và giải thích |
| Hybrid | Có, dùng cùng bộ xếp hạng lỗi với Rule-only | Giải thích theo ngữ cảnh và chat |

Benchmark chính đo độ khớp của nhãn lỗi với đáp án. Độ chính xác giống nhau ở Rule-only và Hybrid phản ánh việc dùng cùng bộ phát hiện. Phần hướng sửa được đánh giá riêng trong [báo cáo Gemini](../evaluation/results/gemini/feedback_review.md).
