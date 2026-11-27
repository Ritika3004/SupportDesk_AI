import clsx from "clsx";
import { ImageOff } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { attachmentUrl, type ImagePayload } from "./api";
import { Modal } from "./ui";

// ---------------- images ----------------
const ALLOWED = ["image/jpeg", "image/png", "image/webp", "image/gif"] as const;
export const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
const MAX_DIM = 1600;

export interface PreparedImage {
  payload: ImagePayload;
  previewUrl: string;
}

function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",")[1] ?? "");
    r.onerror = () => reject(r.error);
    r.readAsDataURL(blob);
  });
}

function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("Could not read that image"));
    img.src = url;
  });
}

/** Validate, downscale to <=1600px (except GIF, to keep animation) and base64-encode. */
export async function prepareImage(file: File): Promise<PreparedImage> {
  if (!(ALLOWED as readonly string[]).includes(file.type)) throw new Error("Please attach a JPEG, PNG, WebP or GIF image.");
  if (file.size > MAX_IMAGE_BYTES) throw new Error("Images must be 5 MB or smaller.");
  const media_type = file.type as ImagePayload["media_type"];
  if (media_type === "image/gif") {
    return { payload: { media_type, data: await blobToBase64(file), filename: file.name }, previewUrl: URL.createObjectURL(file) };
  }
  const srcUrl = URL.createObjectURL(file);
  try {
    const img = await loadImage(srcUrl);
    const scale = Math.min(1, MAX_DIM / Math.max(img.naturalWidth, img.naturalHeight));
    if (scale === 1) {
      return { payload: { media_type, data: await blobToBase64(file), filename: file.name }, previewUrl: srcUrl };
    }
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(img.naturalWidth * scale);
    canvas.height = Math.round(img.naturalHeight * scale);
    canvas.getContext("2d")!.drawImage(img, 0, 0, canvas.width, canvas.height);
    const outType = media_type === "image/png" ? "image/png" : "image/jpeg";
    const blob = await new Promise<Blob>((res, rej) => canvas.toBlob((b) => (b ? res(b) : rej(new Error("Encoding failed"))), outType, 0.85));
    URL.revokeObjectURL(srcUrl);
    return {
      payload: { media_type: outType, data: await blobToBase64(blob), filename: file.name },
      previewUrl: URL.createObjectURL(blob),
    };
  } catch (e) {
    URL.revokeObjectURL(srcUrl);
    throw e;
  }
}

/** Image thumbnail that opens full-size in a modal. Takes a local URL or an attachment id. */
export function ChatImage({ src, attachmentId, className }: { src?: string; attachmentId?: string | null; className?: string }) {
  const [url, setUrl] = useState<string | null>(src ?? null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (src) return setUrl(src);
    if (!attachmentId) return;
    let alive = true;
    attachmentUrl(attachmentId)
      .then((u) => alive && setUrl(u))
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [src, attachmentId]);

  if (failed)
    return (
      <div className={clsx("flex items-center gap-1.5 rounded-lg bg-black/10 px-3 py-2 text-xs", className)}>
        <ImageOff className="h-4 w-4" /> Image unavailable
      </div>
    );
  if (!url) return <div className={clsx("h-32 w-44 animate-pulse rounded-lg bg-black/10", className)} />;
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className={clsx("block overflow-hidden rounded-lg", className)} title="Open image">
        <img src={url} alt="Attachment" className="max-h-56 max-w-full object-cover transition hover:opacity-90" />
      </button>
      <Modal open={open} onClose={() => setOpen(false)} title="Photo" wide>
        <img src={url} alt="Attachment full size" className="mx-auto max-h-[75vh] rounded-lg" />
      </Modal>
    </>
  );
}

// ---------------- languages ----------------
const displayNames = (() => {
  try {
    return new Intl.DisplayNames(["en"], { type: "language" });
  } catch {
    return null;
  }
})();
export function languageLabel(code: string | null | undefined): string {
  if (!code) return "";
  try {
    return displayNames?.of(code) ?? code.toUpperCase();
  } catch {
    return code.toUpperCase();
  }
}

// ---------------- speech ----------------
/* eslint-disable @typescript-eslint/no-explicit-any */
type Recognition = any;
const RecognitionCtor: (new () => Recognition) | undefined =
  typeof window !== "undefined" ? (window as any).SpeechRecognition ?? (window as any).webkitSpeechRecognition : undefined;

export const speechInputSupported = !!RecognitionCtor;
export const speechOutputSupported = typeof window !== "undefined" && "speechSynthesis" in window;

/** Voice input via the Web Speech API. Calls onText with the live transcript. */
export function useSpeechInput(onText: (text: string, final: boolean) => void, lang?: string) {
  const [listening, setListening] = useState(false);
  const recRef = useRef<Recognition | null>(null);
  const cbRef = useRef(onText);
  cbRef.current = onText;

  const stop = useCallback(() => {
    recRef.current?.stop();
  }, []);

  const start = useCallback(() => {
    if (!RecognitionCtor) return;
    const rec: Recognition = new RecognitionCtor();
    rec.continuous = false;
    rec.interimResults = true;
    if (lang) rec.lang = lang;
    rec.onresult = (e: any) => {
      let text = "";
      let final = false;
      for (let i = 0; i < e.results.length; i++) {
        text += e.results[i][0].transcript;
        final = final || e.results[i].isFinal;
      }
      cbRef.current(text, final);
    };
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    recRef.current = rec;
    setListening(true);
    rec.start();
  }, [lang]);

  useEffect(() => () => recRef.current?.abort?.(), []);
  return { supported: speechInputSupported, listening, start, stop };
}

export function speak(text: string, lang?: string | null) {
  if (!speechOutputSupported) return;
  const clean = text
    .replace(/\[\d{1,2}\]/g, "")
    .replace(/\{[^{}]*\}/g, "")
    .replace(/[*_#>`]/g, "")
    .trim();
  if (!clean) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(clean);
  if (lang) u.lang = lang;
  window.speechSynthesis.speak(u);
}

export function stopSpeaking() {
  if (speechOutputSupported) window.speechSynthesis.cancel();
}
