import clsx from "clsx";
import { FileText, FlaskConical, RefreshCw, Search, Trash2, UploadCloud } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type DocumentRow, type SearchHit } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { EmptyState, Skeleton, Spinner, StatusBadge, bytes, timeAgo, usePolling, useToast } from "../../lib/ui";
import { PageHeader } from "./AdminLayout";

export default function DocumentsPage() {
  const toast = useToast();
  const { session } = useAuth();
  const isAdmin = session?.role === "admin";
  const [docs, setDocs] = useState<DocumentRow[] | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(0);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [searching, setSearching] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(() => {
    api.documents().then(setDocs).catch(() => setDocs([]));
  }, []);
  useEffect(load, [load]);
  const busy = docs?.some((d) => d.status === "pending" || d.status === "processing") ?? false;
  usePolling(load, 2000, busy);

  const upload = async (files: FileList | File[]) => {
    const list = Array.from(files);
    setUploading((n) => n + list.length);
    await Promise.all(
      list.map(async (f) => {
        try {
          await api.upload(f);
          toast(`${f.name} uploaded — indexing…`, "info");
        } catch (e) {
          toast(`${f.name}: ${(e as Error).message}`, "error");
        } finally {
          setUploading((n) => n - 1);
        }
      }),
    );
    load();
  };

  const remove = async (d: DocumentRow) => {
    if (!confirm(`Delete ${d.filename}? The bot will stop using it immediately.`)) return;
    try {
      await api.deleteDocument(d.id);
      toast(`${d.filename} deleted`);
      load();
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };

  const runSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    try {
      setHits(await api.search(query.trim(), 5));
    } catch (err) {
      toast((err as Error).message, "error");
    } finally {
      setSearching(false);
    }
  };

  const totalChunks = docs?.reduce((a, d) => a + d.num_chunks, 0) ?? 0;

  return (
    <div className="p-6">
      <PageHeader
        title="Knowledge base"
        subtitle={docs ? `${docs.length} documents · ${totalChunks} searchable chunks` : "Loading…"}
        actions={
          <button className="btn-secondary" onClick={load}>
            <RefreshCw className={clsx("h-4 w-4", busy && "animate-spin")} /> Refresh
          </button>
        }
      />

      {isAdmin && (
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            upload(e.dataTransfer.files);
          }}
          onClick={() => fileRef.current?.click()}
          className={clsx(
            "mb-6 flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition",
            dragging
              ? "border-brand-500 bg-brand-50 dark:bg-brand-950/40"
              : "border-slate-300 bg-white hover:border-brand-400 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:hover:border-brand-600",
          )}
        >
          <input ref={fileRef} type="file" multiple accept=".pdf,.docx,.txt,.md" className="hidden" onChange={(e) => e.target.files && upload(e.target.files)} />
          {uploading > 0 ? <Spinner className="h-8 w-8 text-brand-500" /> : <UploadCloud className="h-8 w-8 text-brand-500" />}
          <p className="mt-3 text-sm font-medium">{uploading > 0 ? `Uploading ${uploading} file(s)…` : "Drop policy documents here, or click to browse"}</p>
          <p className="mt-1 text-xs text-slate-500">PDF, DOCX, TXT or Markdown · up to 20 MB · parsed, chunked and embedded automatically</p>
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-5">
        <div className="card overflow-hidden xl:col-span-3">
          <table className="w-full">
            <thead className="border-b border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-900/60">
              <tr>
                <th className="th">Document</th>
                <th className="th">Status</th>
                <th className="th text-right">Chunks</th>
                <th className="th">Added</th>
                {isAdmin && <th className="th" />}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {docs === null &&
                Array.from({ length: 4 }).map((_, i) => (
                  <tr key={i}>
                    <td className="td" colSpan={5}>
                      <Skeleton className="h-6" />
                    </td>
                  </tr>
                ))}
              {docs?.length === 0 && (
                <tr>
                  <td colSpan={5}>
                    <EmptyState icon={<FileText className="h-5 w-5" />} title="No documents yet" hint="Upload your returns, shipping and FAQ pages to get started." />
                  </td>
                </tr>
              )}
              {docs?.map((d) => (
                <tr key={d.id} className="group hover:bg-slate-50 dark:hover:bg-slate-800/40">
                  <td className="td">
                    <div className="flex items-center gap-2.5">
                      <div className="rounded-md bg-slate-100 p-1.5 dark:bg-slate-800">
                        <FileText className="h-4 w-4 text-slate-500" />
                      </div>
                      <div className="min-w-0">
                        <p className="truncate font-medium">{d.filename}</p>
                        <p className="text-xs text-slate-500">{bytes(d.size_bytes)}</p>
                      </div>
                    </div>
                    {d.error && <p className="mt-1 text-xs text-rose-600">{d.error}</p>}
                  </td>
                  <td className="td">
                    <span className="inline-flex items-center gap-1.5">
                      {(d.status === "processing" || d.status === "pending") && <Spinner className="h-3 w-3 text-brand-500" />}
                      <StatusBadge status={d.status} />
                    </span>
                  </td>
                  <td className="td text-right tabular-nums">{d.num_chunks}</td>
                  <td className="td text-slate-500">{timeAgo(d.created_at)}</td>
                  {isAdmin && (
                    <td className="td">
                      <div className="flex justify-end gap-1 opacity-0 transition group-hover:opacity-100">
                        <button
                          className="btn-ghost !p-1.5"
                          title="Re-index"
                          onClick={() => api.reprocess(d.id).then(() => (toast(`Re-indexing ${d.filename}`, "info"), load()))}
                        >
                          <RefreshCw className="h-4 w-4" />
                        </button>
                        <button className="btn-ghost !p-1.5 text-rose-600" title="Delete" onClick={() => remove(d)}>
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Retrieval playground */}
        <div className="card p-5 xl:col-span-2">
          <div className="flex items-center gap-2">
            <FlaskConical className="h-4 w-4 text-brand-500" />
            <h2 className="text-sm font-semibold">Retrieval playground</h2>
          </div>
          <p className="mt-0.5 text-xs text-slate-500">See exactly which passages the bot would read for a question (hybrid search + re-rank).</p>
          <form onSubmit={runSearch} className="mt-4 flex gap-2">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
              <input className="input pl-8" placeholder="e.g. can I return swimwear?" value={query} onChange={(e) => setQuery(e.target.value)} />
            </div>
            <button className="btn-primary" disabled={searching}>
              {searching ? <Spinner /> : "Search"}
            </button>
          </form>
          <div className="mt-4 space-y-3">
            {hits?.length === 0 && <p className="text-sm text-slate-500">No matching passages.</p>}
            {hits?.map((h, i) => (
              <div key={i} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                <div className="flex items-center justify-between text-xs">
                  <span className="flex items-center gap-1.5 font-medium">
                    <span className="grid h-5 w-5 place-items-center rounded bg-brand-100 text-[11px] text-brand-700 dark:bg-brand-900 dark:text-brand-200">{i + 1}</span>
                    {h.filename}
                    {h.page ? ` · p.${h.page}` : ""}
                  </span>
                  <span className="tabular-nums text-slate-500" title="Cosine similarity">
                    sim {h.similarity.toFixed(2)}
                  </span>
                </div>
                <div className="mt-2 h-1 rounded-full bg-slate-100 dark:bg-slate-800">
                  <div className="h-1 rounded-full bg-brand-500" style={{ width: `${Math.max(4, h.similarity * 100)}%` }} />
                </div>
                <p className="mt-2 line-clamp-4 text-xs leading-relaxed text-slate-600 dark:text-slate-300">{h.content}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
