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

Khi khởi động, API chạy migration Alembic (`alembic upgrade head`), tạo ba phòng ban mặc định nếu database còn trống, và dữ liệu demo nếu `SEED_DEMO_DATA=true`. Tài liệu API: http://localhost:8000/docs (tắt ở production).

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
| `LOGIN_RATE_LIMIT_PER_MINUTE`, `LOGIN_IP_RATE_LIMIT_PER_MINUTE`, `UPLOAD_RATE_LIMIT_PER_MINUTE`, `CHAT_RATE_LIMIT_PER_MINUTE` | Giới hạn tần suất trong bộ nhớ tiến trình. |
| `FORWARDED_ALLOW_IPS` | Biến của uvicorn: địa chỉ reverse proxy được tin để đọc IP thật của người dùng (mặc định `127.0.0.1`). |
| `RAG_MAX_DISTANCE`, `RAG_HISTORY_MESSAGES`, `HNSW_EF_SEARCH` | Ngưỡng độ liên quan khi trích dẫn, số tin nhắn trước đó gửi kèm câu hỏi, độ rộng tìm kiếm HNSW. |
| `MAX_DOCX_UNCOMPRESSED_MB`, `MAX_PDF_PAGES`, `MAX_EXTRACTED_CHARACTERS`, `MAX_CHUNKS_PER_DOCUMENT` | Giới hạn để một file không làm cạn bộ nhớ hay chi phí embedding. |
| `INGESTION_STALE_MINUTES` | Sau bao lâu một job lập chỉ mục đứng yên được coi là đã chết. |
| `SETTINGS_SECRETS_DIR` | Thư mục chứa secret dạng file (ví dụ `/run/secrets/jwt_secret`), dùng trong Docker Compose. |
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

## Migration

Schema nằm trong `alembic/versions`. Khi đổi model, tạo migration mới rồi kiểm tra:

```bash
alembic revision --autogenerate -m "mô tả thay đổi"
alembic upgrade head
alembic check   # CI chạy lệnh này để bảo đảm model và migration khớp nhau
```

Đổi `EMBEDDING_DIMENSIONS` sau khi đã có dữ liệu sẽ bị API từ chối khi khởi động, vì cột vector trong database có số chiều cố định.

Thư mục `migrations/` chỉ còn tài liệu tham khảo:

- `001_pgvector_indexes.sql`: các chỉ mục này đã nằm trong migration Alembic.
- `002_row_level_security.sql`: lớp bảo vệ bổ sung bằng Row Level Security, **chưa bật**. Ứng dụng kết nối bằng chủ sở hữu bảng (bỏ qua RLS trừ khi `FORCE ROW LEVEL SECURITY`), tiến trình lập chỉ mục nền không có ngữ cảnh người dùng, và các biến `app.current_*` chỉ sống trong một transaction. Ứng dụng đã lọc quyền ở tầng truy vấn nên không phụ thuộc vào file này.
