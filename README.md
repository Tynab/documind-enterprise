# DocuMind Enterprise

Hệ thống quản lý công văn và hỏi đáp trên kho tài liệu nội bộ (RAG), có phân quyền theo phòng ban. Người dùng tải PDF, DOCX hoặc TXT lên; hệ thống lưu file gốc trên S3, trích xuất và lập chỉ mục nội dung trong PostgreSQL + pgvector, rồi trả lời câu hỏi kèm nguồn trích dẫn, chỉ trong phạm vi tài liệu người hỏi được phép xem.

| Thư mục | Nội dung |
| --- | --- |
| [`documind-enterprise-fe`](documind-enterprise-fe) | Giao diện web: Next.js 16, React 19, TypeScript |
| [`documind-enterprise-be`](documind-enterprise-be) | API: FastAPI, SQLAlchemy, PostgreSQL + pgvector, S3, OpenAI qua LangChain |

## Tính năng

- **Kho công văn:** tải lên, tìm theo tiêu đề hoặc số hiệu, lọc trạng thái, phân trang, tải file gốc qua link S3 có hạn, xử lý lại tài liệu lỗi, xóa.
- **Phân quyền:** ba vai trò (quản trị, quản lý phòng ban, nhân viên) và bốn phạm vi tài liệu (riêng tư, phòng ban, chia sẻ, toàn doanh nghiệp). Mọi truy vấn, kể cả tìm kiếm vector, đều lọc theo quyền ở backend.
- **Trợ lý tri thức:** hỏi bằng tiếng Việt, câu trả lời chỉ dựa trên đoạn tài liệu tìm được và dẫn nguồn theo trang.
- **Quản trị người dùng:** tạo, sửa, khóa tài khoản, đặt lại mật khẩu; mọi thao tác quan trọng ghi vào nhật ký.

## Chạy nhanh bằng Docker Compose

Cần Docker có Compose v2.

```bash
cp .env.example .env
# Sửa POSTGRES_PASSWORD và JWT_SECRET (ví dụ: openssl rand -hex 32).
# Điền OPENAI_API_KEY nếu muốn lập chỉ mục và hỏi đáp.
docker compose up -d --build
```

- Web: http://localhost:3000
- API: http://localhost:8000 (tài liệu API ở `/docs` khi chạy chế độ development)
- Tài khoản demo: `admin@documind.vn`, `finance@documind.vn`, `hr@documind.vn`, `legal@documind.vn`, mật khẩu `ChangeMe123!`

Compose chạy PostgreSQL + pgvector, SeaweedFS làm kho S3 cục bộ, API và web. Không có `OPENAI_API_KEY` thì vẫn tải file lên được nhưng tài liệu sẽ ở trạng thái lỗi "chưa cấu hình dịch vụ embedding", và trợ lý trả về 503.

Kiểm tra nhanh cả hệ thống sau khi chạy: `bash scripts/smoke-test.sh`.

## Phát triển từng phần

Xem hướng dẫn riêng:

- Backend: [documind-enterprise-be/README.md](documind-enterprise-be/README.md)
- Frontend: [documind-enterprise-fe/README.md](documind-enterprise-fe/README.md)

## Triển khai production

Backend mặc định chạy như production khi không đặt `ENVIRONMENT`, và sẽ **không khởi động** nếu:

- `JWT_SECRET` còn là giá trị mặc định hoặc ngắn hơn 32 ký tự,
- `SEED_DEMO_DATA=true`, hoặc `DATABASE_PASSWORD` còn là mặc định,
- `S3_CREATE_BUCKET_IF_MISSING=true` (chỉ dùng cho môi trường dev).

Tài khoản quản trị đầu tiên được tạo từ `BOOTSTRAP_ADMIN_EMAIL` và `BOOTSTRAP_ADMIN_PASSWORD` (ít nhất 12 ký tự) khi hệ thống chưa có admin nào. Ở production, dùng bucket S3 riêng tư và IAM role thay cho access key nếu có thể; build frontend với `NEXT_PUBLIC_API_URL` trỏ tới API thật và không bật `NEXT_PUBLIC_SHOW_DEMO_ACCOUNTS`.

Một số giới hạn cần biết khi vận hành:

- Lập chỉ mục chạy nền ngay trong tiến trình API, nên mỗi container chỉ chạy **một** worker. Khi API khởi động lại, tài liệu đang xử lý dở được đánh dấu lỗi để người quản lý bấm "xử lý lại".
- Giới hạn tần suất đăng nhập và hỏi đáp nằm trong bộ nhớ của từng tiến trình. Chạy nhiều bản API thì đặt thêm giới hạn ở reverse proxy.
- Chưa có OCR: PDF scan không có lớp text sẽ được đánh dấu "Không có text".

## CI

GitHub Actions (`.github/workflows/ci.yml`) chạy cho mỗi PR và mỗi lần push lên `main`:

1. Backend: `ruff`, `pytest` trên PostgreSQL + pgvector thật, `pip-audit`.
2. Frontend: ESLint, TypeScript, Vitest, `next build`, `npm audit`.
3. Docker Compose: build và chạy cả hệ thống rồi chạy `scripts/smoke-test.sh`.
