import clsx from "clsx";
import { Star } from "lucide-react";
import { useState } from "react";
import { Modal, STAR_LABELS, Spinner } from "../lib/ui";

export function CsatModal({
  open,
  onClose,
  onSubmit,
}: {
  open: boolean;
  onClose: () => void;
  onSubmit: (score: number | undefined, comment: string) => Promise<void>;
}) {
  const [score, setScore] = useState(0);
  const [hover, setHover] = useState(0);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const shown = hover || score;

  const finish = async (skip: boolean) => {
    setBusy(true);
    try {
      await onSubmit(skip ? undefined : score || undefined, skip ? "" : comment);
      setScore(0);
      setComment("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title="How did we do?">
      <p className="text-sm text-slate-500 dark:text-slate-400">Rate this conversation before you go — it helps us improve.</p>
      <div className="mt-5 flex flex-col items-center">
        <div className="flex gap-1.5" onMouseLeave={() => setHover(0)}>
          {[1, 2, 3, 4, 5].map((i) => (
            <button
              key={i}
              type="button"
              onMouseEnter={() => setHover(i)}
              onClick={() => setScore(i)}
              className="rounded-md p-1 transition hover:scale-110 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-400"
              aria-label={`${i} star${i > 1 ? "s" : ""}: ${STAR_LABELS[i - 1]}`}
            >
              <Star className={clsx("h-9 w-9 transition", i <= shown ? "fill-amber-400 text-amber-400" : "text-slate-300 dark:text-slate-600")} />
            </button>
          ))}
        </div>
        <p className={clsx("mt-2 h-5 text-sm font-medium", shown ? "text-amber-600 dark:text-amber-400" : "text-slate-400")}>
          {shown ? STAR_LABELS[shown - 1] : "Select a rating"}
        </p>
      </div>
      <textarea
        className="input mt-4 h-20 resize-none"
        placeholder="Anything we could do better? (optional)"
        value={comment}
        onChange={(e) => setComment(e.target.value)}
        maxLength={2000}
      />
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn-ghost" disabled={busy} onClick={() => finish(true)}>
          Skip
        </button>
        <button className="btn-primary" disabled={busy || !score} onClick={() => finish(false)}>
          {busy ? <Spinner /> : "Submit & end chat"}
        </button>
      </div>
    </Modal>
  );
}
