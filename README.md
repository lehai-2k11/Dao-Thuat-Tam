# Đạo Thuật Tâm (道術心)

Website FastAPI + SQLAlchemy + PostgreSQL, có thể chạy SQLite ở máy cá nhân.

## Chạy trên Windows
1. Cài Python 3.11 trở lên.
2. Mở PowerShell tại thư mục dự án:
   `py -m venv .venv`
   `.\.venv\Scripts\Activate.ps1`
   `pip install -r requirements.txt`
   `uvicorn app.main:app --reload`
3. Mở http://127.0.0.1:8000

## Đưa lên Render
- Tạo Web Service từ GitHub repository.
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Tạo PostgreSQL và đặt biến `DATABASE_URL` bằng Internal Database URL.
- Đặt `SECRET_KEY` thành chuỗi bí mật ngẫu nhiên dài.
- SQLite chỉ phù hợp chạy thử; production nên dùng PostgreSQL.

## Chức năng phiên bản đầu
- Đăng ký, đăng nhập, đăng xuất.
- Đăng bài và phân loại bài viết.
- Bình luận và trả lời một cấp.
- Tác giả khóa/mở đàm đạo của bài mình.
- Tác giả cấm ngôn/gỡ cấm ngôn một tài khoản chỉ trong bài viết đó.
- Nội dung được render dạng văn bản thuần, không cho chèn HTML tùy ý.

## Lưu ý trước khi mở công khai
Đây là bản nền MVP. Trước khi dùng rộng rãi cần bổ sung CSRF token, giới hạn tốc độ đăng nhập/bình luận, xác minh email, chức năng báo cáo và quy trình sao lưu dữ liệu. Không dùng SECRET_KEY mặc định khi triển khai.
