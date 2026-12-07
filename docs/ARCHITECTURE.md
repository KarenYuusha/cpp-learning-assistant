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

## Dữ liệu người học

- SQLite giữ mức độ thành thạo theo chủ đề, kết quả nộp, mã lỗi và mức gợi ý đã xem. Báo cáo năng lực dùng ca mẫu đối chiếu được gần nhất của mỗi bài để tổng hợp bằng chứng theo kỹ năng.
- Trình duyệt giữ mã hồ sơ cục bộ. Hộp thoại hồ sơ tải dữ liệu theo mã này. Xem [phạm vi bảo vệ dữ liệu](../SECURITY.md) trước khi dùng ngoài máy cá nhân.
- Chat giữ tối đa sáu lượt hỏi đáp gần nhất làm ngữ cảnh trong bộ nhớ của server. Khi bật Gemini, mã nguồn, ngữ cảnh chẩn đoán và câu hỏi chat được gửi đến Gemini.
- Báo cáo offline truy vấn SQLite ở chế độ chỉ đọc. Bản xuất thường có dữ liệu học tập, vì vậy hãy lưu ngoài thư mục Git.

## Ba chế độ đánh giá

| Chế độ | Chạy ca thử và dùng luật | Phản hồi |
|---|---|---|
| Rule-only | Có | Gợi ý dựa trên dữ liệu và mẫu có sẵn |
| LLM-only | Chạy qua benchmark với mã nguồn và đặc tả ca thử | Đề xuất nhãn lỗi và giải thích |
| Hybrid | Có, dùng cùng bộ xếp hạng lỗi với Rule-only | Giải thích theo ngữ cảnh và chat |

Benchmark chính đo độ khớp của nhãn lỗi với đáp án. Độ chính xác giống nhau ở Rule-only và Hybrid phản ánh việc dùng cùng bộ phát hiện. Phần hướng sửa được đánh giá riêng trong [báo cáo Gemini](../evaluation/results/gemini/feedback_review.md).
