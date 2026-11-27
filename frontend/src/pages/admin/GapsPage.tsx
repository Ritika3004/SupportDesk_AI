import clsx from "clsx";
import { AlertTriangle, ChevronDown, ExternalLink, Lightbulb, RefreshCw, Sparkles, UploadCloud } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type KnowledgeGap } from "../../lib/api";
import { Badge, EmptyState, Modal, Skeleton, Spinner, timeAgo, useToast } from "../../lib/ui";
import { PageHeader } from "./AdminLayout";

const PLACEHOLDER_RE = /\[\[ADMIN:[^\]]*\]\]/g;

export default function GapsPage() {
  const toast = useToast();
  const [gaps, setGaps] = useState<KnowledgeGap[] | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [drafting, setDrafting] = useState<string | null>(null);
  const [editor, setEditor] = useState<{ gapId: string; title: string; content: string } | null>(null);
  const [publishing, setPublishing] = useState(false);
  const textRef = useRef<HTMLTextAreaElement>(null);

  const load = useCallback(() => {
    api.knowledgeGaps().then(setGaps).catch(() => setGaps([]));
  }, []);
  useEffect(load, [load]);

  const draft = async (g: KnowledgeGap) => {
    setDrafting(g.id);
    try {
      const d = await api.draftArticle(g.questions.map((q) => q.text));
      setEditor({ gapId: g.id, title: d.title, content: d.content });
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setDrafting(null);
    }
  };

  const placeholders = useMemo(() => editor?.content.match(PLACEHOLDER_RE) ?? [], [editor?.content]);

  const jumpToPlaceholder = () => {
    const el = textRef.current;
    if (!el || !editor) return;
    const idx = editor.content.search(/\[\[ADMIN:/);
    if (idx < 0) return;
    const end = editor.content.indexOf("]]", idx) + 2;
    el.focus();
    el.setSelectionRange(idx, end);
  };

  const publish = async () => {
    if (!editor || placeholders.length) return;
    setPublishing(true);
    try {
      const questions = gaps?.find((x) => x.id === editor.gapId)?.questions.map((q) => q.text) ?? [];
      const doc = await api.publishArticle(editor.title.trim(), editor.content, questions);
      toast(`Published "${doc.filename}" — the bot can answer these questions now.`);
      setGaps((all) => all?.filter((g) => g.id !== editor.gapId) ?? null);
      setEditor(null);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setPublishing(false);
    }
  };

  return (
    <div className="p-6">
      <PageHeader
        title="Knowledge gaps"
        subtitle="Questions the bot couldn't answer, grouped by theme. Turn them into help articles in one click."
        actions={
          <button className="btn-secondary" onClick={load}>
            <RefreshCw className="h-4 w-4" /> Refresh
          </button>
        }
      />

      <div className="space-y-3">
        {gaps === null && Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-24" />)}
        {gaps?.length === 0 && (
          <div className="card">
            <EmptyState icon={<Lightbulb className="h-5 w-5" />} title="No knowledge gaps" hint="When customers ask things your documents don't cover, they'll be grouped here." />
          </div>
        )}
        {gaps?.map((g) => {
          const open = expanded === g.id;
          return (
            <div key={g.id} className="card overflow-hidden">
              <div className="flex flex-wrap items-center gap-4 p-4">
                <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-amber-50 text-amber-600 dark:bg-amber-950 dark:text-amber-300">
                  <span className="text-base font-semibold tabular-nums">{g.count}</span>
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">“{g.sample}”</p>
                  <p className="mt-0.5 text-xs text-slate-500">
                    {g.count} unanswered question{g.count === 1 ? "" : "s"} · last asked {timeAgo(g.last_asked)}
                  </p>
                </div>
                <button className="btn-ghost !py-1.5 text-xs" onClick={() => setExpanded(open ? null : g.id)}>
                  Questions <ChevronDown className={clsx("h-4 w-4 transition", open && "rotate-180")} />
                </button>
                <button className="btn-primary !py-1.5 text-xs" onClick={() => draft(g)} disabled={drafting !== null}>
                  {drafting === g.id ? <Spinner /> : <Sparkles className="h-4 w-4" />} Draft article
                </button>
              </div>
              {open && (
                <ul className="divide-y divide-slate-100 border-t border-slate-100 bg-slate-50/60 dark:divide-slate-800 dark:border-slate-800 dark:bg-slate-900/40">
                  {g.questions.map((q, i) => (
                    <li key={i} className="flex items-center gap-3 px-5 py-2.5 text-sm">
                      <span className="flex-1">{q.text}</span>
                      <span className="text-xs text-slate-400">{timeAgo(q.created_at)}</span>
                      <a href={`#/admin/inbox?c=${q.conversation_id}`} className="text-brand-600 hover:text-brand-700 dark:text-brand-400" title="Open conversation">
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          );
        })}
      </div>

      <Modal open={editor !== null} onClose={() => !publishing && setEditor(null)} title="Review AI-drafted article" wide>
        {editor && (
          <div>
            <label className="label" htmlFor="gap-title">
              Title
            </label>
            <input id="gap-title" className="input" value={editor.title} onChange={(e) => setEditor({ ...editor, title: e.target.value })} />
            <div className="mb-1.5 mt-4 flex items-center justify-between">
              <label className="label !mb-0" htmlFor="gap-content">
                Content (Markdown)
              </label>
              {placeholders.length > 0 ? (
                <button type="button" onClick={jumpToPlaceholder}>
                  <Badge tone="amber">
                    <AlertTriangle className="h-3 w-3" /> {placeholders.length} placeholder{placeholders.length === 1 ? "" : "s"} to fill — click to jump
                  </Badge>
                </button>
              ) : (
                <Badge tone="green">Ready to publish</Badge>
              )}
            </div>
            <textarea
              id="gap-content"
              ref={textRef}
              className="input h-80 resize-y font-mono text-[13px] leading-relaxed"
              value={editor.content}
              onChange={(e) => setEditor({ ...editor, content: e.target.value })}
            />
            <p className="mt-2 text-xs text-slate-500">
              The AI never invents policy. Replace every <code className="rounded bg-amber-100 px-1 text-amber-800 dark:bg-amber-900 dark:text-amber-200">[[ADMIN: …]]</code> with your real
              policy before publishing.
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button className="btn-secondary" onClick={() => setEditor(null)} disabled={publishing}>
                Discard
              </button>
              <button className="btn-primary" onClick={publish} disabled={publishing || placeholders.length > 0 || !editor.title.trim()}>
                {publishing ? <Spinner /> : <UploadCloud className="h-4 w-4" />} Publish to knowledge base
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
