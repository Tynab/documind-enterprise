"use client";

import {
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  Filter,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Share2,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";

import { ShareDialog } from "@/components/share-dialog";
import { StatusBadge } from "@/components/status-badge";
import { apiFetch, getErrorMessage } from "@/lib/api";
import { documentTypeLabel, formatBytes, formatDate } from "@/lib/format";
import type { DocumentList, DocumentRecord } from "@/lib/types";

const PAGE_SIZE = 20;
const POLL_INTERVAL_MS = 4000;
const BUSY_STATUSES = new Set(["uploaded", "processing"]);
const RETRYABLE_STATUSES = new Set(["failed", "no_text"]);

export default function DocumentsPage() {
  return (
    <Suspense fallback={<div className="table-loading">Đang tải kho tài liệu…</div>}>
      <DocumentsFromUrl />
    </Suspense>
  );
}

function DocumentsFromUrl() {
  const searchFromUrl = useSearchParams().get("search") ?? "";
  // Remount when the top-bar search changes the URL, so its term is applied.
  return <DocumentsView key={searchFromUrl} initialSearch={searchFromUrl} />;
}

function DocumentsView({ initialSearch }: { initialSearch: string }) {
  const [documents, setDocuments] = useState<DocumentList | null>(null);
  const [search, setSearch] = useState(initialSearch);
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [sharing, setSharing] = useState<DocumentRecord | null>(null);
  const latestLoad = useRef(0);

  const loadDocuments = useCallback(
    async (quiet = false) => {
      // Only the newest request may update the list: a slow poll that started
      // with older filters must not overwrite a newer answer.
      const requestId = ++latestLoad.current;
      if (!quiet) setLoading(true);
      const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
      if (search.trim()) params.set("search", search.trim());
      if (status) params.set("status", status);
      try {
        const data = await apiFetch<DocumentList>(`/documents?${params.toString()}`);
        if (requestId !== latestLoad.current) return;
        setDocuments(data);
        if (!quiet) setError("");
      } catch (caught) {
        if (requestId === latestLoad.current && !quiet) {
          setError(getErrorMessage(caught, "Không thể tải danh sách tài liệu."));
        }
      } finally {
        if (requestId === latestLoad.current && !quiet) setLoading(false);
      }
    },
    [page, search, status],
  );

  useEffect(() => {
    const timer = window.setTimeout(() => void loadDocuments(), 250);
    return () => window.clearTimeout(timer);
  }, [loadDocuments]);

  // Keep "uploaded/processing" rows moving without a manual refresh.
  const hasBusyDocuments = documents?.items.some((item) => BUSY_STATUSES.has(item.status));
  useEffect(() => {
    if (!hasBusyDocuments) return;
    // Chained timeouts: the next poll starts only after the previous answer.
    let timer = 0;
    let stopped = false;
    const poll = async () => {
      await loadDocuments(true);
      if (!stopped) timer = window.setTimeout(poll, POLL_INTERVAL_MS);
    };
    timer = window.setTimeout(poll, POLL_INTERVAL_MS);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [hasBusyDocuments, loadDocuments]);

  const totalPages = Math.max(1, Math.ceil((documents?.total ?? 0) / PAGE_SIZE));

  const runAction = async (document: DocumentRecord, action: () => Promise<void>) => {
    setBusyId(document.id);
    setError("");
    try {
      await action();
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setBusyId(null);
    }
  };

  const downloadDocument = (document: DocumentRecord) =>
    runAction(document, async () => {
      const result = await apiFetch<{ url: string }>(`/documents/${document.id}/download`);
      // The link answers with "Content-Disposition: attachment", so this
      // downloads without leaving the page; a popup after an await is blocked.
      window.location.assign(result.url);
    });

  const reprocessDocument = (document: DocumentRecord) =>
    runAction(document, async () => {
      await apiFetch(`/documents/${document.id}/reprocess`, { method: "POST" });
      await loadDocuments(true);
    });

  const deleteDocument = (document: DocumentRecord) => {
    if (!window.confirm(`Xóa tài liệu “${document.title}”? Thao tác này không thể hoàn tác.`)) {
      return;
    }
    return runAction(document, async () => {
      await apiFetch(`/documents/${document.id}`, { method: "DELETE" });
      // Step back if the last row of the last page was removed.
      if (documents && documents.items.length === 1 && page > 1) setPage(page - 1);
      else await loadDocuments(true);
    });
  };

  return (
    <div>
      <section className="page-heading">
        <div><span className="eyebrow">Kho công văn</span><h1>Tài liệu doanh nghiệp</h1><p>Quản lý file gốc, trạng thái lập chỉ mục và quyền truy cập.</p></div>
        <Link href="/upload" className="primary-button"><Plus size={18} /> Tải tài liệu</Link>
      </section>

      <section className="document-toolbar">
        <div className="search-input">
          <Search size={18} />
          <input
            value={search}
            onChange={(event) => { setSearch(event.target.value); setPage(1); }}
            placeholder="Tìm theo tiêu đề hoặc số công văn…"
            aria-label="Tìm tài liệu"
          />
        </div>
        <div className="filter-control"><Filter size={17} /><select value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }} aria-label="Lọc trạng thái"><option value="">Mọi trạng thái</option><option value="ready">Sẵn sàng</option><option value="uploaded">Chờ xử lý</option><option value="processing">Đang xử lý</option><option value="failed">Xử lý lỗi</option><option value="no_text">Không có text</option></select></div>
        <button className="icon-button" onClick={() => void loadDocuments()} aria-label="Tải lại" title="Tải lại"><RefreshCw size={18} className={loading ? "spin" : ""} /></button>
        <span className="document-total">{documents?.total ?? 0} tài liệu</span>
      </section>

      {error && <div className="notice error" role="alert">{error}</div>}

      <section className="panel table-panel">
        <div className="document-table-head">
          <span>Tài liệu</span><span>Phòng ban</span><span>Loại</span><span>Trạng thái</span><span>Cập nhật</span><span />
        </div>
        {loading && !documents ? (
          <div className="table-loading">Đang tải kho tài liệu…</div>
        ) : documents?.items.length ? documents.items.map((document) => {
          const manageable = document.can_manage;
          const busy = busyId === document.id;
          return (
            <div className="document-table-row" key={document.id}>
              <div className="document-cell-main">
                <div className="document-icon"><FileText size={20} /></div>
                <div>
                  <strong>{document.title}</strong>
                  <span>{document.document_number || document.original_filename} · {formatBytes(document.file_size)}</span>
                  {document.status_message && document.status !== "ready" && (
                    <span className="document-status-note">{document.status_message}</span>
                  )}
                </div>
              </div>
              <span className="department-tag"><i style={{ background: document.department.color }} />{document.department.name}</span>
              <span>{documentTypeLabel[document.document_type] ?? document.document_type}</span>
              <StatusBadge status={document.status} />
              <span>{formatDate(document.updated_at)}</span>
              <div className="row-actions">
                <button onClick={() => void downloadDocument(document)} disabled={busy} title="Tải file" aria-label={`Tải file ${document.title}`}><Download size={17} /></button>
                {manageable && RETRYABLE_STATUSES.has(document.status) && (
                  <button onClick={() => void reprocessDocument(document)} disabled={busy} title="Xử lý lại" aria-label={`Xử lý lại ${document.title}`}><RotateCcw size={17} /></button>
                )}
                {manageable && (
                  <button onClick={() => setSharing(document)} disabled={busy} title="Chia sẻ" aria-label={`Chia sẻ ${document.title}`}><Share2 size={17} /></button>
                )}
                {manageable && (
                  <button onClick={() => void deleteDocument(document)} disabled={busy} title="Xóa tài liệu" aria-label={`Xóa ${document.title}`} className="danger"><Trash2 size={17} /></button>
                )}
              </div>
            </div>
          );
        }) : (
          <div className="empty-state"><div className="empty-icon"><FileText size={29} /></div><h3>Chưa có tài liệu phù hợp</h3><p>Thay đổi bộ lọc hoặc tải tài liệu đầu tiên lên hệ thống.</p><Link href="/upload" className="primary-button"><Plus size={17} /> Tải tài liệu</Link></div>
        )}
      </section>

      {sharing && <ShareDialog document={sharing} onClose={() => setSharing(null)} />}

      {totalPages > 1 && (
        <nav className="pagination" aria-label="Phân trang">
          <button className="icon-button" onClick={() => setPage(page - 1)} disabled={page <= 1} aria-label="Trang trước"><ChevronLeft size={18} /></button>
          <span>Trang {page} / {totalPages}</span>
          <button className="icon-button" onClick={() => setPage(page + 1)} disabled={page >= totalPages} aria-label="Trang sau"><ChevronRight size={18} /></button>
        </nav>
      )}
    </div>
  );
}
