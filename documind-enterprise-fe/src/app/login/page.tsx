"use client";

import { ArrowRight, FileArchive, LockKeyhole, ShieldCheck, Sparkles } from "lucide-react";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import { getErrorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { safeNextPath } from "@/lib/navigation";

// Demo shortcuts only show when the build opts in (local/demo deployments).
const SHOW_DEMO_ACCOUNTS = process.env.NEXT_PUBLIC_SHOW_DEMO_ACCOUNTS === "true";
const DEMO_PASSWORD = process.env.NEXT_PUBLIC_DEMO_PASSWORD ?? "ChangeMe123!";

const demoAccounts = [
  { label: "Tài chính", email: "finance@documind.vn" },
  { label: "Nhân sự", email: "hr@documind.vn" },
  { label: "Pháp lý", email: "legal@documind.vn" },
];

export default function LoginPage() {
  const router = useRouter();
  const { user, loading, login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!loading && user) router.replace(safeNextPath(window.location.search));
  }, [loading, user, router]);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (submitting) return;
    setSubmitting(true);
    setError("");
    try {
      await login(email, password);
    } catch (caught) {
      setError(getErrorMessage(caught, "Không thể kết nối máy chủ."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="login-page">
      <section className="login-story">
        <div className="login-brand">
          <div className="brand-mark light"><FileArchive size={22} /></div>
          <div><strong>DocuMind</strong><span>Enterprise</span></div>
        </div>
        <div className="story-copy">
          <span className="eyebrow light"><Sparkles size={15} /> Kho tri thức có kiểm soát</span>
          <h1>Công văn rõ ràng.<br />Tri thức trong tầm tay.</h1>
          <p>
            Tập trung tài liệu nội bộ, bảo toàn quyền truy cập phòng ban và tìm câu trả lời
            có dẫn nguồn trong vài giây.
          </p>
          <div className="story-points">
            <div><ShieldCheck size={19} /><span>Phân quyền Tài chính, Nhân sự và Pháp lý</span></div>
            <div><LockKeyhole size={19} /><span>File gốc trên S3, dữ liệu tìm kiếm trong pgvector</span></div>
          </div>
        </div>
        <div className="story-quote">
          <span>“</span>
          <p>Mỗi câu trả lời đều quay về đúng tài liệu, đúng trang và đúng người được phép xem.</p>
        </div>
      </section>

      <section className="login-panel">
        <form className="login-card" onSubmit={handleSubmit}>
          <div className="login-heading">
            <span className="eyebrow">Cổng nội bộ</span>
            <h2>Chào mừng trở lại</h2>
            <p>Đăng nhập bằng tài khoản phòng ban của bạn.</p>
          </div>

          <label>
            Email công việc
            <input
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              autoComplete="email"
              required
            />
          </label>
          <label>
            Mật khẩu
            <input
              type="password"
              minLength={8}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
              required
            />
          </label>

          {error && <div className="form-error" role="alert">{error}</div>}

          <button className="primary-button full" type="submit" disabled={submitting}>
            {submitting ? "Đang đăng nhập…" : "Vào không gian làm việc"}
            {!submitting && <ArrowRight size={18} />}
          </button>

          {SHOW_DEMO_ACCOUNTS && (
            <>
              <div className="demo-divider"><span>Tài khoản dùng thử</span></div>
              <div className="demo-accounts">
                {demoAccounts.map((account) => (
                  <button
                    key={account.email}
                    type="button"
                    onClick={() => {
                      setEmail(account.email);
                      setPassword(DEMO_PASSWORD);
                    }}
                  >
                    <span>{account.label.charAt(0)}</span>{account.label}
                  </button>
                ))}
              </div>
              <p className="demo-password">Mật khẩu demo: <code>{DEMO_PASSWORD}</code></p>
            </>
          )}
        </form>
      </section>
    </main>
  );
}
