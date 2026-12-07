# Hướng dẫn chạy C++ Learning Assistant

## Chạy trực tiếp trên WSL hoặc Linux

Dùng lệnh cài đặt và khởi động trong [README](README.md#chạy-trên-linux-hoặc-wsl).
Mặc định, server ở địa chỉ [127.0.0.1:8000](http://127.0.0.1:8000/) và chạy Rule-only.
Điều này phù hợp để chấm mã mẫu và thử giao diện cục bộ.

## Docker Compose và Neo4j

Cần Docker Compose v2. Sao chép mẫu cấu hình và thay mật khẩu Neo4j trong `.env`.
Đặt cấu hình LLM trong `.env.llm` nếu sử dụng. Giữ cả hai tệp ở máy đang chạy.

```bash
cp .env.example .env
cp .env.llm.example .env.llm
docker compose up -d --build neo4j app
docker compose --profile seed up --abort-on-container-exit neo4j-seed
```

Lệnh seed đọc các tệp Cypher có sẵn trong những thư mục ontology theo
danh sách của [script nạp seed](load_neo4j_seed.sh). Compose dùng hồ sơ SQLite
trong bộ nhớ khi chưa đặt `KE_UNI_PROFILE_DB` trỏ vào vùng lưu trữ đã gắn.
Để thử Compose, dùng môi trường đáng tin cậy vì cấu hình ánh xạ cổng lên host.
Xem [phạm vi vận hành](SECURITY.md).

| Trang | Địa chỉ |
|---|---|
| Ứng dụng | [127.0.0.1:8000](http://127.0.0.1:8000/) |
| Swagger UI | [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) |
| Neo4j Browser, nếu chạy Compose | [127.0.0.1:7474](http://127.0.0.1:7474/) |

## Tiến độ theo chủ đề khi chạy bằng WSL

Lệnh `python run.py` lưu mức độ thành thạo và mã lượt đã chấm vào SQLite tại
`${XDG_STATE_HOME:-$HOME/.local/state}/ke-uni/mastery.sqlite3`. Dùng biến
`KE_UNI_PROFILE_DB` để chọn đường dẫn khác hoặc đặt thành `:memory:` để thử
với hồ sơ tạm. Nếu khởi động trực tiếp bằng Uvicorn, đặt biến này thành đường
dẫn SQLite để giữ tiến độ giữa các lần chạy.

Chọn một bài trong kho bài tập để xem tiến độ ngay dưới ô chọn bài.
Các bài cùng chủ đề dùng chung mức độ thành thạo và số lượt nộp đã chấm.
Tiến độ ghi nhận các lượt chạy được ca mẫu của bài. Dùng cùng địa chỉ ứng dụng
và cùng hồ sơ trình duyệt để mở lại tiến độ đã lưu.
Hội thoại theo lượt chẩn đoán dùng bộ nhớ của tiến trình server.

## Lịch sử nộp bài

Chọn bài trong kho rồi mở **Lịch sử nộp bài** để xem 10 lượt gần nhất của bài đó.
C++ Learning Assistant lưu kết quả, mã lỗi và mức gợi ý đã hiển thị vào cùng SQLite với tiến độ.
Lịch sử bắt đầu từ các lượt chẩn đoán mới và không lưu mã nguồn, nội dung gợi ý
hay câu hỏi trong hội thoại. Mở gợi ý không tạo thêm lượt nộp.

Dòng **Không còn phát hiện** so sánh với lượt gần nhất của chính bài đó đã chạy
xong ca mẫu và cho kết quả đối chiếu được. Ca biên dịch lỗi hoặc ca tự nhập vẫn
xuất hiện trong lịch sử, nhưng không dùng để kết luận lỗi ở lượt trước đã biến mất.

## Báo cáo offline và hồ sơ năng lực

Trên web, bấm **Hồ sơ năng lực** dưới ô chọn bài để xem dữ liệu mới nhất
của hồ sơ trình duyệt hiện tại.

Để xuất báo cáo, chạy từ thư mục C++ Learning Assistant bằng cùng môi trường Python với ứng dụng:

```bash
python -m evaluation.analyze_learning_history
python -m evaluation.analyze_learning_history --format json
```

Có thể chỉ định tệp khác bằng `--db /đường/dẫn/mastery.sqlite3`.
Báo cáo chỉ đọc SQLite, dùng mã hồ sơ trình duyệt đã biến đổi và tổng hợp lỗi
theo bài, chủ đề và kỹ năng. Phần gợi ý phân biệt thứ tự hiển thị với mức hỗ trợ
nội bộ. Số bài đạt của mỗi kỹ năng dùng lượt ca mẫu đối chiếu được gần nhất
của từng bài. Mỗi hồ sơ trình duyệt được tổng hợp riêng.

## Chọn LLM trên giao diện

Chọn **Ollama Local** hoặc **Google Gemini** và chọn model trước khi chấm.
Xem [cách cấu hình Ollama Local và Gemini](diagnostic_pipeline/README.md).

## Chat với trợ lý

Chọn **Google Gemini** hoặc **Ollama Local**, rồi chẩn đoán một lượt để mở
**Chat với trợ lý**. Trợ lý dùng đề bài, mã nguồn, kết quả chấm và các lỗi
của lượt đó. Bạn có thể hỏi về vị trí lỗi, độ phức tạp, cách cải thiện
hoặc một thuật toán khác. Với câu hỏi về lỗi, chat hiển thị chẩn đoán có sẵn
và bằng chứng từ hệ thống. Hãy chấm lại sau khi thay đổi mã nguồn.

Server giữ tối đa sáu lượt hỏi đáp gần nhất làm ngữ cảnh. Chat thuộc phiên
chẩn đoán hiện tại và không được ghi vào SQLite. Khi chọn Gemini, câu hỏi
và ngữ cảnh chat được gửi đến Google.
