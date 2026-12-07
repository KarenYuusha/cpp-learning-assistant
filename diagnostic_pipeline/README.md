## Nhà cung cấp phản hồi LLM

Trong giao diện C++ Learning Assistant, chọn **Phản hồi LLM → Ollama Local** hoặc
**Google Gemini**, rồi chọn model. **Rule-only** là lựa chọn ban đầu.
Lựa chọn trên giao diện áp dụng cho từng lượt chẩn đoán.

### Ollama Local

Chạy Ollama ở địa chỉ mà tiến trình C++ Learning Assistant có thể truy cập. Mặc định là
`http://127.0.0.1:11434`. Kiểm tra ngay từ shell chạy C++ Learning Assistant:

```bash
curl -fsS http://127.0.0.1:11434/api/tags
```

Nếu Ollama dùng địa chỉ khác, đặt `OLLAMA_LOCAL_URL` trong môi trường server.
Danh sách Local lấy các model đã có trên server Ollama và loại các model
proxy Cloud được đánh dấu trong danh sách. Muốn giữ toàn bộ suy luận Local
trên máy, có thể đặt `OLLAMA_NO_CLOUD=1` cho tiến trình Ollama. Khi chạy trong WSL, C++ Learning Assistant thử loopback Windows qua `curl.exe` nếu kết nối
đến địa chỉ Local mặc định bị từ chối. Giữ Ollama Windows đang chạy và bật
WSL interop để dùng cách này. Nếu cần kết nối trực tiếp, có thể dùng
[mạng mirrored của WSL](https://learn.microsoft.com/en-us/windows/wsl/networking#mirrored-mode-networking)
để WSL truy cập Ollama qua `127.0.0.1`.

### Google Gemini

Tạo khóa ở [Google AI Studio](https://aistudio.google.com/apikey). Nếu dùng hạn mức miễn phí,
hãy dùng một dự án chưa bật thanh toán. Nhập khóa vào chính terminal WSL sẽ chạy C++ Learning Assistant:

```bash
read -rsp 'Gemini API key: ' GEMINI_API_KEY
printf '\n'
export GEMINI_API_KEY
```

Khởi động lại C++ Learning Assistant bằng `python run.py` trong cùng terminal. Chọn **Google Gemini**
trong ô **Phản hồi LLM**. Máy chủ giữ API key và gửi mã nguồn cùng ngữ cảnh chẩn đoán
đến Gemini khi chấm bài ở chế độ này.

Model mặc định là `gemini-3.1-flash-lite`, có hạn mức miễn phí theo
[bảng giá Gemini](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite).
Đặt `GEMINI_MODEL` để thay model được phép dùng trên server. Giao diện kiểm tra
model đó qua Gemini API và chọn model nếu khả dụng. Có thể điều chỉnh
`GEMINI_TIMEOUT_SECONDS` khi cần.

Các ví dụ Python dùng `LLM_BACKEND=local|gemini`. Với Ollama Local, đặt thêm
`OLLAMA_MODEL`. Để chạy benchmark với Gemini, dùng
`python -m evaluation.run_evaluation --backend gemini` trong môi trường đã có API key.
