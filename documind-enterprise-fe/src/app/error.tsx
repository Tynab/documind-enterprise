"use client";

import { RotateCcw } from "lucide-react";

export default function ErrorPage({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className="app-loader" role="alert">
      <h1>Đã có lỗi xảy ra</h1>
      <span>Trang không hiển thị được. Hãy thử lại, nếu vẫn lỗi thì tải lại trình duyệt.</span>
      <button className="secondary-button" onClick={reset}><RotateCcw size={16} /> Thử lại</button>
    </main>
  );
}
