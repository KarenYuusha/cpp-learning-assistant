# Chuẩn bị bản phát hành GitHub công khai

## Bản xuất

Dùng một repo Git mới dành riêng cho bản công khai. Bản xuất chứa mã, ontology, kiểm thử, dữ liệu benchmark mẫu và tài liệu vận hành. Thuộc tính `export-ignore` loại thư mục tài liệu môn học, slide, tệp Office tạm và bản yêu cầu nội bộ khỏi bản xuất. Git lưu tên và email trong commit, vì vậy bản công khai nên bắt đầu từ commit mới với định danh công khai bạn chọn.

Từ thư mục dự án đang làm việc trên WSL:

```bash
release_dir="$(mktemp -d "$HOME/cpp-learning-assistant.XXXXXX")"
git archive --format=tar HEAD | tar -xf - -C "$release_dir"
cd "$release_dir"
git init -b main
```

## Trước khi đăng

1. Mở `git status --short` và kiểm tra các tệp sắp thêm. Sử dụng Gitleaks để kiểm tra khóa hoặc token trong thư mục. Chế độ `--redact=100` dùng để che kết quả nếu có phát hiện.
2. Kiểm tra quyền công bố mã, dữ liệu và tài liệu của nhóm. Nếu muốn cấp quyền sử dụng lại, hãy thống nhất giấy phép với các tác giả rồi thêm tệp `LICENSE`. [Hướng dẫn giấy phép của GitHub](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)
3. Chọn tên hiển thị và email công khai cho commit. GitHub hỗ trợ địa chỉ `noreply` lấy từ phần cài đặt email. [Cài đặt địa chỉ email commit](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/setting-your-commit-email-address)
4. Tạo repo rỗng trên GitHub và chọn **Public** khi đã kiểm tra quyền công bố. Thay `ACCOUNT` bằng tài khoản GitHub của bạn.

```bash
gitleaks dir --redact=100 .
git config --local user.name 'YOUR_PUBLIC_NAME'
git config --local user.email 'YOUR_GITHUB_NOREPLY_EMAIL'
git add .
git diff --cached --check
git commit -m "Publish C++ Learning Assistant initial release"
git remote add origin 'https://github.com/ACCOUNT/cpp-learning-assistant.git'
git push -u origin main
```

Nếu phát hiện khóa thật trong repo cũ, thu hồi hoặc thay khóa và kiểm tra các bản sao đã từng chia sẻ. Làm mới lịch sử cho bản công khai xử lý dữ liệu được xuất tại thời điểm hiện tại. Các bản sao từng được phát hành cần được xử lý riêng. [Hướng dẫn của GitHub về dữ liệu nhạy cảm](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)
