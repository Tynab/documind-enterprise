# DocuMind Enterprise

Hệ thống quản lý công văn và hỏi đáp trên kho tài liệu nội bộ (RAG), có phân quyền theo phòng ban. Người dùng tải PDF, DOCX hoặc TXT lên; hệ thống lưu file gốc trên S3, trích xuất và lập chỉ mục nội dung trong PostgreSQL + pgvector, rồi trả lời câu hỏi kèm nguồn trích dẫn, chỉ trong phạm vi tài liệu người hỏi được phép xem.

| Thư mục | Nội dung |
| --- | --- |
| [`documind-enterprise-fe`](documind-enterprise-fe) | Giao diện web: Next.js 16, React 19, TypeScript |
| [`documind-enterprise-be`](documind-enterprise-be) | API: FastAPI, SQLAlchemy, PostgreSQL + pgvector, S3, OpenAI qua LangChain |

## Tính năng

- **Kho công văn:** tải lên, tìm theo tiêu đề hoặc số hiệu, lọc trạng thái, phân trang, tải file gốc qua link S3 có hạn, xử lý lại tài liệu lỗi, xóa.
- **Phân quyền:** ba vai trò (quản trị, quản lý phòng ban, nhân viên) và bốn phạm vi tài liệu (riêng tư, phòng ban, phòng ban + người được chia sẻ, toàn doanh nghiệp). Người quản lý tài liệu có thể chia sẻ thêm cho phòng ban khác hoặc từng người. Tài liệu "riêng tư" chỉ chủ sở hữu (và admin) xem được, kể cả quản lý phòng ban cũng không. Tài liệu bảo mật hoặc hạn chế không thể đặt phạm vi toàn doanh nghiệp, tài liệu hạn chế không chia sẻ ra ngoài phòng ban. Mọi truy vấn, kể cả tìm kiếm vector, đều lọc theo quyền ở backend.
- **Trợ lý tri thức:** hỏi bằng tiếng Việt, câu trả lời chỉ dựa trên đoạn tài liệu tìm được và dẫn nguồn theo trang.
- **Quản trị:** tạo, sửa, khóa tài khoản, đặt lại mật khẩu, thêm phòng ban; hệ thống luôn giữ ít nhất một admin đang hoạt động. Đặt lại mật khẩu, khóa tài khoản, đổi vai trò hoặc đăng xuất đều làm mọi token cũ hết hiệu lực. Mọi thao tác quan trọng ghi vào nhật ký.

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

Compose chạy PostgreSQL + pgvector, SeaweedFS làm kho S3 cục bộ, API và web. Mọi cổng chỉ mở trên `127.0.0.1`, vì kho S3 cục bộ không có kiểm soát truy cập và tài khoản demo dùng mật khẩu ai cũng biết. Muốn mở cho máy khác trong mạng tin cậy, xem `BIND_ADDRESS` và các biến `*_PUBLIC_URL` trong `.env.example`, đồng thời tắt `SEED_DEMO_DATA`.

Không có `OPENAI_API_KEY` thì vẫn tải file lên được nhưng tài liệu sẽ ở trạng thái lỗi "chưa cấu hình dịch vụ embedding", và trợ lý trả về 503.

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

Schema database được quản lý bằng Alembic và tự nâng cấp khi API khởi động. Database tạo từ phiên bản trước (chưa có Alembic) được nhận diện và nâng cấp mà không mất dữ liệu.

Một số giới hạn cần biết khi vận hành:

- Lập chỉ mục chạy nền ngay trong tiến trình API, nên mỗi container chỉ chạy **một** worker. Mỗi tài liệu chỉ được một job nhận xử lý. Tài liệu đứng yên quá `INGESTION_STALE_MINUTES` (mặc định 30 phút, ví dụ do API khởi động lại) được đánh dấu lỗi để người quản lý bấm "xử lý lại".
- File DOCX bung ra quá `MAX_DOCX_UNCOMPRESSED_MB` hoặc PDF quá `MAX_PDF_PAGES` trang bị từ chối trước khi đọc, để một file nhỏ không làm cạn bộ nhớ.
- Giới hạn tần suất đăng nhập, tải lên và hỏi đáp nằm trong bộ nhớ của từng tiến trình. Sau reverse proxy, đặt `FORWARDED_ALLOW_IPS` bằng địa chỉ proxy để API thấy IP thật của người dùng; nếu không, mọi người dùng chung một giới hạn theo IP.
- Tìm kiếm vector dùng chỉ mục HNSW. Với pgvector 0.8 trở lên (image `pgvector/pgvector:pg17`), API bật iterative scan để bộ lọc phân quyền ít làm mất kết quả; khi chỉ mục vẫn trả về quá ít kết quả, API tìm chính xác trên các tài liệu người dùng được xem.
- Chưa có OCR: PDF scan không có lớp text sẽ được đánh dấu "Không có text".

## CI

GitHub Actions (`.github/workflows/ci.yml`) chạy cho mỗi PR và mỗi lần push lên `main`:

1. Backend: `ruff`, `pytest` trên PostgreSQL + pgvector thật, kiểm tra migration Alembic khớp model, `pip-audit`.
2. Frontend: ESLint, TypeScript, Vitest (gồm test component với jsdom), `next build`, `npm audit`.
3. Docker Compose: build và chạy cả hệ thống rồi chạy `scripts/smoke-test.sh`.

Các action trong workflow được ghim theo commit SHA.
