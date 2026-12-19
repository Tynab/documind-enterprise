# documind-enterprise-be

API của DocuMind Enterprise: FastAPI, SQLAlchemy 2, PostgreSQL + pgvector, Amazon S3 (boto3), embedding và trả lời bằng OpenAI qua LangChain.

## Chạy khi phát triển

Cần Python 3.12+, PostgreSQL có extension `vector`, và một bucket S3 (hoặc kho tương thích S3 như SeaweedFS trong `docker-compose.yml` ở thư mục gốc).

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env   # đặt ENVIRONMENT=development và sửa các giá trị
uvicorn app.main:app --reload
```

Khi khởi động, API tự tạo extension `vector`, các bảng, chỉ mục HNSW, ba phòng ban mặc định, và dữ liệu demo nếu `SEED_DEMO_DATA=true`. Tài liệu API: http://localhost:8000/docs (tắt ở production).

## Cấu hình chính

Xem đầy đủ trong `.env.example`. Những biến quan trọng:

| Biến | Ghi chú |
| --- | --- |
| `ENVIRONMENT` | `development`, `test` hoặc `production`. Không đặt thì là `production` và API kiểm tra cấu hình an toàn trước khi chạy. |
| `JWT_SECRET` | Bắt buộc ở production, ít nhất 32 ký tự. |
| `DATABASE_*` | Kết nối PostgreSQL. |
| `S3_*` | Bucket riêng tư. `S3_ENDPOINT_URL` / `S3_PUBLIC_ENDPOINT_URL` chỉ cần khi dùng kho tương thích S3. |
| `OPENAI_API_KEY` | Cần để lập chỉ mục và trả lời. `OPENAI_CHAT_MODEL` hỗ trợ cả model GPT-5 / o-series. |
| `MAX_UPLOAD_SIZE_MB` | Giới hạn file; request lớn hơn bị từ chối trước khi đọc body (413). |
| `LOGIN_RATE_LIMIT_PER_MINUTE`, `CHAT_RATE_LIMIT_PER_MINUTE` | Giới hạn tần suất trong bộ nhớ tiến trình. |
| `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` | Tạo admin đầu tiên khi chưa có admin. |

## Kiểm thử

Test tích hợp chạy trên PostgreSQL + pgvector thật (S3 và OpenAI được thay bằng bản giả trong bộ nhớ). Tạo một database trống rồi:

```bash
TEST_DATABASE_HOST=localhost TEST_DATABASE_PORT=5432 \
TEST_DATABASE_NAME=documind_test TEST_DATABASE_USER=documind TEST_DATABASE_PASSWORD=documind \
python -m pytest -q
ruff check app tests
```

Không kết nối được database thì các test tích hợp được bỏ qua (CI đặt `REQUIRE_DATABASE=1` để bắt buộc chạy). **Test xóa toàn bộ bảng trong database được chỉ định**, đừng trỏ vào database thật.

## Thư mục `migrations`

- `001_pgvector_indexes.sql`: các chỉ mục này giờ được tạo tự động khi khởi động; file giữ lại để tham khảo.
- `002_row_level_security.sql`: lớp bảo vệ bổ sung bằng Row Level Security, **chưa bật mặc định**. Trước khi áp dụng, cần cho tiến trình lập chỉ mục nền một role được bỏ qua RLS, vì nó không có ngữ cảnh người dùng; ngoài ra các biến `app.current_*` chỉ sống trong một transaction, nên mọi truy vấn sau `commit()` trong cùng request cũng sẽ không thấy dữ liệu. Ứng dụng đã lọc quyền ở tầng truy vấn nên không phụ thuộc vào file này.

Dự án chưa dùng công cụ migration (Alembic); bảng được tạo bằng `create_all`, nên khi thêm cột vào bảng đã có dữ liệu cần viết SQL thay đổi bảng.
