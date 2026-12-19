import Link from "next/link";

export default function NotFound() {
  return (
    <main className="app-loader">
      <h1>Không tìm thấy trang</h1>
      <span>Đường dẫn không tồn tại hoặc đã được đổi.</span>
      <Link href="/dashboard" className="secondary-button">Về trang tổng quan</Link>
    </main>
  );
}
