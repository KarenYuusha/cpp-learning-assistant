# C++ Learning Assistant

Trợ lý học C/C++ có hướng dẫn theo từng lỗi. C++ Learning Assistant chạy ca kiểm thử, phân tích mã nguồn và dùng các luật cùng dữ liệu tri thức để đưa ra chẩn đoán. Khi chọn LLM, người học có thể hỏi tiếp về vị trí lỗi, cách sửa, độ phức tạp hoặc phương án khác.

Dự án được phát triển trong môn **Biểu diễn tri thức**. Ứng dụng hiện phù hợp để chạy và trình diễn cục bộ với mã nguồn tin cậy.

## Tính năng

| Tính năng | Cách sử dụng |
|---|---|
| Kiểm thử và chẩn đoán | Chọn một bài trong kho hoặc nhập đề bài. Kết quả hiển thị trạng thái ca thử và các lỗi có bằng chứng. |
| Gợi ý thích ứng | Chọn **Xem gợi ý** ở một lỗi. Mỗi lỗi có chuỗi gợi ý riêng, chọn theo mức độ thành thạo. |
| Chat với trợ lý | Chọn **Ollama Local** hoặc **Google Gemini**, chấm bài rồi mở chat theo lượt chẩn đoán. |
| Bản đồ khái niệm | Xem các khái niệm và quan hệ liên quan đến lỗi dưới dạng danh sách có thể mở rộng. |
| Hồ sơ năng lực | Mở **Hồ sơ năng lực** dưới ô chọn bài. Dữ liệu được tổng hợp theo kỹ năng từ lịch sử của trình duyệt hiện tại. |
| Lộ trình học | Theo dõi luồng **Tính tổng mảng → Tìm giá trị lớn nhất → Đảo ngược mảng**. |
| Benchmark | Chạy Rule-only, LLM-only và Hybrid trên cùng các ca C++ có nhãn. |

## Chạy trên Linux hoặc WSL

Cần Python 3.12 và Clang. Clang-Tidy bổ sung bằng chứng phân tích tĩnh. Trên Ubuntu hoặc WSL Ubuntu, cài công cụ hệ thống nếu chưa có:

```bash
sudo apt update
sudo apt install clang clang-tidy g++
```

Tại thư mục gốc, tạo môi trường Python rồi chạy ứng dụng:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

Nếu dùng uv:

```bash
uv run --python 3.12 --with-requirements requirements.txt python run.py
```

Mở [C++ Learning Assistant](http://127.0.0.1:8000/). Chế độ mặc định là **Rule-only** với kho tri thức trong bộ nhớ. API được mô tả ở [Swagger UI](http://127.0.0.1:8000/docs).

Xem [hướng dẫn chạy, lưu tiến độ và sử dụng UI](README_local_web_app.md) hoặc [cấu hình Ollama Local và Google Gemini](diagnostic_pipeline/README.md).

## Kiến trúc

```mermaid
flowchart TD
    UI[Giao diện web] --> API[FastAPI]
    API --> Grading[Tác tử chấm bài]
    Grading --> Diagnosis[Tác tử chẩn đoán]
    Rules[Luật và ontology] --> Diagnosis
    Diagnosis --> Path[Tác tử lộ trình học]
    Diagnosis --> LLM[LLM giải thích và chat tùy chọn]
    Diagnosis --> SQLite[SQLite lưu tiến độ và lịch sử]
    SQLite --> Skills[Hồ sơ năng lực]
```

Các tác tử được điều phối tuần tự. Khuyến nghị và gợi ý dựa trên dữ liệu của lượt chẩn đoán. LLM giải thích lỗi đã được hệ thống xác định và hỗ trợ hỏi đáp, còn xếp hạng lỗi do luật quyết định trong chế độ Hybrid. [Chi tiết kiến trúc và luồng dữ liệu](docs/ARCHITECTURE.md)

## Kiểm thử và đánh giá

Sau khi cài `pytest` trong môi trường Python ở trên:

```bash
python -m pytest -q
python -m evaluation.run_evaluation --backend mock --output-dir /tmp/ke-uni-benchmark
```

Lần đánh giá với Gemini thật trên 13 ca C++ cho kết quả khớp nhãn **13/13 ở Rule-only**, **10/13 ở LLM-only** và **13/13 ở Hybrid**. Bộ đo có một bài hợp lệ. Báo cáo ghi riêng độ chính xác, độ sẵn có của phản hồi và chất lượng hướng sửa. [Kết quả nhận diện](evaluation/results/gemini/evaluation_report.md) · [Rà soát phản hồi](evaluation/results/gemini/feedback_review.md)

## Tệp hướng dẫn

- [Cách chạy trên WSL hoặc Docker, hồ sơ năng lực và báo cáo offline](README_local_web_app.md)
- [Cấu hình LLM](diagnostic_pipeline/README.md)
- [Kiến trúc, ontology và các chế độ đánh giá](docs/ARCHITECTURE.md)
- [Quy trình chuẩn bị bản công khai](docs/PUBLIC_RELEASE.md)
- [Phạm vi vận hành và cách báo lỗi bảo mật](SECURITY.md)
