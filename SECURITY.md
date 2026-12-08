# Bảo mật và dữ liệu

## Phạm vi vận hành

C++ Learning Assistant biên dịch và thực thi mã C/C++ bằng tiến trình cục bộ. Trình chạy đặt giới hạn tài nguyên trên Linux hoặc WSL. Hãy dùng mã nguồn tin cậy và truy cập ứng dụng qua loopback. Cấu hình hiện tại dành cho trình diễn cục bộ. Hồ sơ trình duyệt là mã định danh dùng trong ứng dụng, còn việc triển khai cho nhiều người cần cơ chế xác thực và cô lập thực thi phù hợp.

Repo mã nguồn công khai và quyền truy cập ứng dụng đang chạy là hai việc riêng. Launcher `python run.py` lắng nghe tại `127.0.0.1:8000`. Khi thử Docker Compose, rà lại các cổng host của ứng dụng và Neo4j trước khi chạy.

## Các tệp giữ trên máy

| Dữ liệu | Nơi lưu hoặc cấu hình |
|---|---|
| Khóa Gemini | `GEMINI_API_KEY` trong môi trường của server hoặc `.env.llm` cục bộ |
| Mật khẩu Neo4j | `.env` cục bộ |
| Tiến độ, lịch sử và lượt xem gợi ý | SQLite theo `KE_UNI_PROFILE_DB` hoặc thư mục trạng thái mặc định |
| Lượt nộp và mastery theo thuật toán | Neo4j khi được bật, gồm mã hồ sơ đã băm, mã lượt, kết quả, nhãn lỗi và mức gợi ý ban đầu |
| Báo cáo hồ sơ, log chạy ứng dụng và tài liệu môn học | Thư mục riêng ngoài bản xuất công khai |

Giữ tệp môi trường, SQLite, các bản xuất dữ liệu học tập, log và khóa ngoài Git. Các tệp `.env.example` và `.env.llm.example` chỉ chứa cấu hình mẫu. Khi chọn Gemini, dùng mã nguồn được phép gửi đến nhà cung cấp.

## Báo lỗi bảo mật

Dùng mục báo cáo bảo mật riêng tư nếu repo đã bật tính năng đó. Trao đổi với người duy trì qua kênh riêng nếu mức độ ảnh hưởng chưa rõ. Khi gửi mô tả, che khóa, đường dẫn cá nhân, mã hồ sơ và dữ liệu bài nộp. Nếu một khóa đã bị chia sẻ ngoài phạm vi dự kiến, thu hồi hoặc thay khóa trước khi dọn dữ liệu. [Hướng dẫn xử lý dữ liệu nhạy cảm của GitHub](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)
