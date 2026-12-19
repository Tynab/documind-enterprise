# documind-enterprise-fe

Giao diện web của DocuMind Enterprise: Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4.

## Chạy khi phát triển

Cần Node.js 20.9 trở lên (CI dùng Node 22) và API đang chạy (xem `../documind-enterprise-be`).

```bash
npm ci
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1 NEXT_PUBLIC_SHOW_DEMO_ACCOUNTS=true npm run dev
```

Mở http://localhost:3000.

## Biến môi trường

Các biến `NEXT_PUBLIC_*` được gắn vào bundle lúc build, nên đổi giá trị thì phải build lại.

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000/api/v1` | Địa chỉ API mà trình duyệt gọi |
| `NEXT_PUBLIC_MAX_UPLOAD_MB` | `25` | Giới hạn kích thước file kiểm tra ở trình duyệt, nên trùng `MAX_UPLOAD_SIZE_MB` của API |
| `NEXT_PUBLIC_SHOW_DEMO_ACCOUNTS` | `false` | Hiện nút chọn tài khoản demo ở trang đăng nhập |
| `NEXT_PUBLIC_DEMO_PASSWORD` | `ChangeMe123!` | Mật khẩu demo điền sẵn khi bấm nút demo |

## Lệnh

| Lệnh | Việc làm |
| --- | --- |
| `npm run dev` | Chạy server phát triển |
| `npm run lint` | ESLint |
| `npm run typecheck` | Kiểm tra kiểu TypeScript |
| `npm test` | Vitest (xử lý lỗi API, chuyển hướng sau đăng nhập, định dạng, quyền) |
| `npm run build` / `npm start` | Build và chạy bản production (`output: standalone`) |

## Cấu trúc

- `src/app/login`: đăng nhập; quay lại trang đang mở nhờ tham số `next` (chỉ nhận đường dẫn cùng site).
- `src/app/(workspace)`: các trang sau đăng nhập: tổng quan, kho tài liệu, tải lên, trợ lý, quản trị người dùng.
- `src/lib/api.ts`: gọi API, chuẩn hóa thông báo lỗi; khi phiên hết hạn (401) thì tự đăng xuất.
- `src/lib/auth-context.tsx`: trạng thái đăng nhập. Token lưu trong `localStorage`.

> Lưu ý: dự án dùng Next.js 16. Đọc `node_modules/next/dist/docs/` trước khi đổi API của Next (xem `AGENTS.md`).
