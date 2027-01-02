# Đạo Thuật Tâm — v3

Website thư viện tư tưởng và không gian bàn đàm đạo, chạy FastAPI + PostgreSQL.

## Chạy trên Render
1. Tạo Web Service từ repository GitHub này.
2. Build Command: `pip install -r requirements.txt`
3. Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
4. Gắn PostgreSQL và đặt biến môi trường:
   - `DATABASE_URL`: URL PostgreSQL do Render cung cấp.
   - `SECRET_KEY`: chuỗi ngẫu nhiên dài, không chia sẻ công khai.
   - `ADMIN_USERNAME`: tên đăng nhập quản trị, chỉ chữ/số/gạch dưới, 3–40 ký tự.
   - `ADMIN_PASSWORD`: mật khẩu quản trị tối thiểu 12 ký tự.

Nếu đã có tài khoản trùng `ADMIN_USERNAME`, ứng dụng sẽ nâng tài khoản đó thành admin; không ghi đè mật khẩu đang có. Nếu chưa có, ứng dụng tạo tài khoản admin mới.

## Chạy thử trên máy
Windows PowerShell:
```powershell
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:SECRET_KEY="thay-bang-chuoi-ngau-nhien"
$env:ADMIN_USERNAME="admin"
$env:ADMIN_PASSWORD="MatKhauDaiHon12KyTu"
uvicorn app.main:app --reload
```
Mở `http://127.0.0.1:8000`.

## Ghi chú dữ liệu
Ứng dụng dùng `create_all` và migration bổ sung cột an toàn cho một số phiên bản trước. Không xóa database khi nâng cấp. Hãy sao lưu PostgreSQL trước khi triển khai thay đổi lớn.
