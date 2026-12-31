# Đạo Thuật Tâm (道術心)

Website FastAPI + SQLAlchemy + PostgreSQL, giao diện tiếng Việt.

## Triển khai thủ công trên Render

- Root Directory: để trống
- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Python: file `.python-version` ghim Python 3.13
- `DATABASE_URL`: Internal Database URL của PostgreSQL hiện tại
- `SECRET_KEY`: chuỗi ngẫu nhiên dài, riêng tư (không dùng giá trị mẫu)
- `ADMIN_USERNAME`: tên tài khoản quản trị đầu tiên (3-40 ký tự chữ/số/_)
- `ADMIN_PASSWORD`: mật khẩu khởi tạo Admin, tối thiểu 12 ký tự

### Tạo tài khoản Admin đầu tiên

1. Trong Render → Web Service → Environment, thêm `ADMIN_USERNAME` và `ADMIN_PASSWORD`.
2. Đặt `SECRET_KEY` bằng chuỗi bí mật ngẫu nhiên dài.
3. Lưu thay đổi và triển khai lại.
4. Ứng dụng tự tạo tài khoản Admin nếu tên đó chưa tồn tại. Nếu tài khoản đã tồn tại, ứng dụng nâng vai trò tài khoản đó thành Admin và mở khóa tài khoản; mật khẩu hiện có không bị ghi đè.
5. Đăng nhập bằng tài khoản này, chọn mục **Quản trị** trên thanh điều hướng.
6. Sau khi đăng nhập được, có thể giữ hai biến ADMIN_USERNAME/ADMIN_PASSWORD để ứng dụng bảo đảm tài khoản đó luôn giữ vai trò Admin. Không chia sẻ các giá trị này.

Nếu đã có một tài khoản trùng `ADMIN_USERNAME`, hãy chắc chắn ông biết mật khẩu hiện tại của tài khoản đó trước khi triển khai.

## Cập nhật từ v1

Bản này dùng migration bổ sung: thêm `role`, `is_active`, `is_deleted` và các bảng quản trị mới. Không chủ động xóa bảng hoặc dữ liệu cũ. Tuy nhiên, luôn nên sao lưu PostgreSQL trước khi cập nhật ứng dụng.

## Chạy thử trên Windows

1. Cài Python 3.13.
2. Mở PowerShell tại thư mục dự án:
   `py -3.13 -m venv .venv`
   `.\.venv\Scripts\Activate.ps1`
   `pip install -r requirements.txt`
   `uvicorn app.main:app --reload`
3. Mở http://127.0.0.1:8000

## Chức năng

- Đăng ký, đăng nhập, đăng xuất.
- Phân quyền Admin / Moderator / Thành viên.
- Admin quản lý tài khoản, vai trò Moderator, khóa/mở tài khoản.
- Admin quản lý chuyên mục và thông báo toàn website.
- Admin/Moderator kiểm duyệt bài viết, bình luận, báo cáo.
- Thùng rác bài viết, khôi phục; Admin có thể xóa vĩnh viễn bài trong thùng rác.
- Nhật ký hoạt động quản trị.
- Tác giả sửa bài, khóa/mở Đàm Đạo và cấm ngôn người dùng chỉ trong bài của mình.
- Báo cáo bài viết và bình luận.
- Nội dung bài viết/bình luận hiển thị dạng văn bản, không cho chèn HTML tùy ý.

## Lưu ý bảo mật và vận hành

Đây là bản nâng cấp chức năng quản trị, chưa phải bản kiểm định bảo mật độc lập. Trước khi mở đăng ký công khai rộng rãi, nên bổ sung CSRF token đầy đủ, giới hạn tốc độ đăng nhập/đăng bình luận, xác minh email, chính sách quyền riêng tư, sao lưu tự động và quy trình xử lý dữ liệu. Dùng HTTPS do Render cung cấp; không đưa các biến bí mật vào GitHub. Nên bật backup PostgreSQL và kiểm tra chính sách lưu trữ của gói đang sử dụng.
