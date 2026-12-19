"use client";

import { FormEvent, useEffect, useState } from "react";

import { Modal } from "@/components/modal";
import { apiFetch, getErrorMessage } from "@/lib/api";
import type { Department, DocumentRecord, DocumentSharing } from "@/lib/types";

/** Choose the other departments and people who may read a document. */
export function ShareDialog({
  document,
  onClose,
}: {
  document: DocumentRecord;
  onClose: () => void;
}) {
  const [departments, setDepartments] = useState<Department[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [emails, setEmails] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const restricted = document.security_level === "restricted";

  useEffect(() => {
    let active = true;
    Promise.all([
      apiFetch<Department[]>("/departments"),
      apiFetch<DocumentSharing>(`/documents/${document.id}/sharing`),
    ])
      .then(([allDepartments, sharing]) => {
        if (!active) return;
        setDepartments(allDepartments.filter((item) => item.id !== document.department.id));
        setSelected(
          new Set(
            sharing.grants
              .filter((grant) => grant.grantee_type === "department")
              .map((grant) => grant.grantee_id),
          ),
        );
        setEmails(
          sharing.grants
            .filter((grant) => grant.grantee_type === "user")
            .map((grant) => grant.label)
            .join("\n"),
        );
      })
      .catch((caught) => active && setError(getErrorMessage(caught)))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [document.id, document.department.id]);

  const toggle = (id: string) => {
    setSaved(false);
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (saving) return;
    setSaving(true);
    setError("");
    setSaved(false);
    const userEmails = emails
      .split(/[\s,;]+/)
      .map((item) => item.trim())
      .filter(Boolean);
    try {
      await apiFetch(`/documents/${document.id}/sharing`, {
        method: "PUT",
        body: JSON.stringify({ department_ids: [...selected], user_emails: userEmails }),
      });
      setSaved(true);
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal titleId="share-title" eyebrow="Chia sẻ có chọn lọc" title={document.title} onClose={onClose}>
      {loading ? (
        <div className="table-loading">Đang tải quyền chia sẻ…</div>
      ) : (
        <form onSubmit={submit} className="share-form">
          {restricted && (
            <p className="password-target">Tài liệu hạn chế chỉ dùng trong phòng ban, không chia sẻ ra ngoài được.</p>
          )}
          <fieldset disabled={restricted}>
            <legend>Phòng ban khác được xem</legend>
            {departments.map((department) => (
              <label key={department.id} className="share-option">
                <input
                  type="checkbox"
                  checked={selected.has(department.id)}
                  onChange={() => toggle(department.id)}
                />
                <i style={{ backgroundColor: department.color }} aria-hidden="true" />
                {department.name}
              </label>
            ))}
          </fieldset>
          <label className="share-emails">
            Người được xem (email, mỗi dòng một người)
            <textarea
              rows={3}
              value={emails}
              disabled={restricted}
              onChange={(event) => { setEmails(event.target.value); setSaved(false); }}
              placeholder="ten@congty.vn"
            />
          </label>
          {error && <div className="notice error modal-error" role="alert">{error}</div>}
          {saved && <div className="notice success" role="status">Đã lưu quyền chia sẻ.</div>}
          <footer>
            <button type="button" className="secondary-button" onClick={onClose}>Đóng</button>
            <button className="primary-button" disabled={saving || restricted}>
              {saving ? "Đang lưu…" : "Lưu chia sẻ"}
            </button>
          </footer>
        </form>
      )}
    </Modal>
  );
}
