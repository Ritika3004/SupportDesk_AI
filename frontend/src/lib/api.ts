// Typed client for the SupportDesk API. All calls go through /api (Vite proxy in dev,
// FastAPI serves the same prefix in production).

export type Role = "admin" | "agent" | "customer";

export interface Session {
  token: string;
  role: Role;
  email: string;
  companySlug: string;
}

export interface Citation {
  index: number;
  document_id: string;
  filename: string;
  page: number | null;
  snippet: string;
}

export interface ToolCallLog {
  name: string;
  arguments: Record<string, unknown>;
  is_error: boolean;
}

export type Channel = "web" | "widget" | "email" | "whatsapp";

export interface Message {
  id: string;
  role: "user" | "assistant" | "agent" | "system";
  content: string;
  language?: string | null;
  topic?: string | null;
  attachment_id?: string | null;
  citations: Citation[] | null;
  tool_calls: ToolCallLog[] | null;
  answered: boolean | null;
  escalated: boolean;
  retrieval_score?: number | null;
  latency_ms?: number | null;
  feedback_rating: number | null;
  feedback_comment?: string | null;
  created_at: string;
}

export interface PendingAction {
  id: string;
  tool_name?: string;
  tool?: string;
  summary: string;
  status?: string;
}

export interface Conversation {
  id: string;
  title: string;
  status: "open" | "escalated" | "closed";
  escalation_reason: string | null;
  total_input_tokens: number;
  total_output_tokens: number;
  total_cost_usd: string;
  created_at: string;
  updated_at: string | null;
  customer_email: string | null;
  last_message: string | null;
  channel?: Channel;
  csat_score?: number | null;
  csat_comment?: string | null;
  language?: string | null;
}

export interface Memory {
  id: string;
  kind: "fact" | "conversation";
  content: string;
  created_at: string;
}

export interface KnowledgeGap {
  id: string;
  count: number;
  sample: string;
  last_asked: string;
  questions: { text: string; conversation_id: string; created_at: string }[];
}

export interface TopicRow {
  topic: string;
  label: string;
  count: number;
  answer_rate: number | null;
  escalation_rate: number | null;
  csat: number | null;
}

export interface TopicsReport {
  topics: TopicRow[];
  daily: ({ day: string } & Record<string, number | string>)[];
  languages: { language: string; label: string; count: number }[];
}

export interface ChannelsInfo {
  email_webhook: string;
  whatsapp_webhook: string;
  smtp_configured: boolean;
  twilio_configured: boolean;
}

export interface OutboxItem {
  id: string;
  channel: "email" | "whatsapp";
  to: string;
  subject: string | null;
  body: string;
  status: string;
  created_at: string;
  conversation_id: string | null;
}

export interface ImagePayload {
  media_type: "image/jpeg" | "image/png" | "image/webp" | "image/gif";
  data: string;
  filename?: string;
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
  pending_actions: PendingAction[];
}

export interface Order {
  id: string;
  order_number: string;
  status: string;
  items: { name: string; qty?: number }[];
  total_amount: string;
  currency: string;
  carrier: string | null;
  tracking_number: string | null;
  placed_at: string;
  delivered_at: string | null;
  final_sale: boolean;
  customer_email: string | null;
}

export interface DocumentRow {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  status: "pending" | "processing" | "ready" | "failed";
  error: string | null;
  num_chunks: number;
  created_at: string;
}

export interface SearchHit {
  document_id: string;
  filename: string;
  page: number | null;
  similarity: number;
  score: number;
  content: string;
}

export interface Ticket {
  id: string;
  conversation_id: string | null;
  subject: string;
  description: string;
  order_number: string | null;
  priority: "low" | "normal" | "high";
  kind: "customer_request" | "escalation" | "damage_claim";
  status: string;
  created_at: string;
  attachment_id?: string | null;
}

export interface Stats {
  conversations: number;
  escalated_conversations: number;
  escalation_reasons: Record<string, number>;
  answers: number;
  unanswered: number;
  answer_rate: number | null;
  feedback: { up: number; down: number };
  tokens: { input: number; output: number };
  cost_usd: string;
  avg_latency_ms: number | null;
  avg_retrieval_score: number | null;
  documents: Record<string, number>;
  daily: { day: string; answers: number; failed: number; cost_usd: string }[];
  csat?: { average: number | null; count: number; distribution: Record<string, number> };
  channels?: Partial<Record<Channel, number>>;
}

export interface FailedAnswer {
  message_id: string;
  conversation_id: string;
  question: string | null;
  answer: string;
  answered: boolean | null;
  escalated: boolean;
  feedback_rating: number | null;
  feedback_comment: string | null;
  retrieval_score: number | null;
  created_at: string;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

let SESSION_KEY = "sd-session";
const WIDGET_SESSION_KEY = "sd-widget-session";

/** Widget (iframe) mode keeps its own guest session so it never clobbers the main login. */
export function setSessionKey(key: string) {
  SESSION_KEY = key;
}
export function enableWidgetSession() {
  setSessionKey(WIDGET_SESSION_KEY);
}
export const isWidgetMode = () => SESSION_KEY === WIDGET_SESSION_KEY;

export function loadSession(): Session | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    return raw ? (JSON.parse(raw) as Session) : null;
  } catch {
    return null;
  }
}

export function saveSession(s: Session | null) {
  try {
    if (s) localStorage.setItem(SESSION_KEY, JSON.stringify(s));
    else localStorage.removeItem(SESSION_KEY);
  } catch {
    /* storage unavailable: session lives in memory only */
  }
}

let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}

async function request<T>(method: string, path: string, body?: unknown, form?: FormData): Promise<T> {
  const session = loadSession();
  const headers: Record<string, string> = {};
  if (session) headers.Authorization = `Bearer ${session.token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api${path}`, {
    method,
    headers,
    body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
  });
  if (res.status === 401 && session) onUnauthorized();
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  login: (company_slug: string, email: string, password: string) =>
    request<{ access_token: string; role: Role }>("POST", "/auth/login", { company_slug, email, password }),
  conversations: (status?: string) =>
    request<Conversation[]>("GET", `/conversations${status ? `?status_filter=${status}` : ""}`),
  conversation: (id: string) => request<ConversationDetail>("GET", `/conversations/${id}`),
  orders: () => request<Order[]>("GET", "/orders"),
  feedback: (messageId: string, rating: 1 | -1, comment?: string) =>
    request<void>("POST", `/messages/${messageId}/feedback`, { rating, comment }),
  confirmAction: (id: string) => request<{ ticket_id: string }>("POST", `/actions/${id}/confirm`),
  cancelAction: (id: string) => request<{ status: string }>("POST", `/actions/${id}/cancel`),
  stats: () => request<Stats>("GET", "/admin/stats"),
  failedAnswers: () => request<FailedAnswer[]>("GET", "/admin/failed-answers"),
  tickets: () => request<Ticket[]>("GET", "/admin/tickets"),
  updateTicket: (id: string, status: string) => request<Ticket>("PATCH", `/admin/tickets/${id}`, { status }),
  agentReply: (conversationId: string, message: string) =>
    request<{ id: string }>("POST", `/admin/conversations/${conversationId}/reply`, { message }),
  resolve: (conversationId: string) =>
    request<{ status: string }>("POST", `/admin/conversations/${conversationId}/resolve`),
  documents: () => request<DocumentRow[]>("GET", "/documents"),
  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<DocumentRow>("POST", "/documents", undefined, form);
  },
  deleteDocument: (id: string) => request<void>("DELETE", `/documents/${id}`),
  reprocess: (id: string) => request<DocumentRow>("POST", `/documents/${id}/reprocess`),
  search: (query: string, top_k = 5) => request<SearchHit[]>("POST", "/documents/search", { query, top_k }),
  guest: (company_slug: string, name?: string) =>
    request<{ access_token: string; role: Role }>("POST", "/auth/guest", { company_slug, name: name || undefined }),
  publicCompany: (slug: string) => request<{ name: string; slug: string }>("GET", `/public/companies/${encodeURIComponent(slug)}`),
  closeConversation: (id: string, score?: number, comment?: string) =>
    request<{ status: string }>("POST", `/conversations/${id}/close`, { score, comment: comment || undefined }),
  memory: () => request<Memory[]>("GET", "/me/memory"),
  deleteMemory: (id: string) => request<void>("DELETE", `/me/memory/${id}`),
  clearMemory: () => request<void>("DELETE", "/me/memory"),
  draftReply: (conversationId: string) =>
    request<{ draft: string; citations: Citation[] }>("POST", `/admin/conversations/${conversationId}/draft`),
  knowledgeGaps: () => request<KnowledgeGap[]>("GET", "/admin/knowledge-gaps"),
  draftArticle: (questions: string[]) =>
    request<{ title: string; content: string }>("POST", "/admin/knowledge-gaps/draft", { questions }),
  publishArticle: (title: string, content: string, questions: string[] = []) =>
    request<DocumentRow>("POST", "/admin/knowledge-gaps/publish", { title, content, questions }),
  topics: () => request<TopicsReport>("GET", "/admin/topics"),
  channels: () => request<ChannelsInfo>("GET", "/admin/channels"),
  simulate: (body: { channel: "email" | "whatsapp"; sender: string; subject?: string; text: string }) =>
    request<{ conversation_id: string; reply: string }>("POST", "/admin/channels/simulate", body),
  outbox: () => request<OutboxItem[]>("GET", "/admin/outbox"),
};

// ---- Authenticated attachment images (fetched as blobs, cached per id) ----
const attachmentCache = new Map<string, Promise<string>>();
export function attachmentUrl(id: string): Promise<string> {
  let p = attachmentCache.get(id);
  if (!p) {
    const session = loadSession();
    p = fetch(`/api/attachments/${id}`, {
      headers: session ? { Authorization: `Bearer ${session.token}` } : {},
    }).then(async (r) => {
      if (!r.ok) throw new ApiError(r.status, "Image unavailable");
      return URL.createObjectURL(await r.blob());
    });
    p.catch(() => attachmentCache.delete(id));
    attachmentCache.set(id, p);
  }
  return p;
}

// ---- Streaming chat over SSE (POST, so EventSource can't be used) ----

export type ChatEvent =
  | { type: "meta"; conversation_id: string; language?: string; language_label?: string }
  | { type: "memory_saved"; fact: string }
  | { type: "token"; text: string }
  | { type: "tool"; name: string; status: string }
  | { type: "pending_action"; id: string; tool: string; summary: string }
  | { type: "escalated"; reason: string }
  | {
      type: "done";
      message_id: string;
      answer: string;
      citations: Citation[];
      answered: boolean;
      escalated: boolean;
      escalation_reason: string | null;
      retrieval_score?: number;
      usage?: { input_tokens: number; output_tokens: number; cost_usd: string };
      language?: string;
      topic?: string;
      attachment_id?: string | null;
    }
  | { type: "error"; message: string };

export async function streamChat(
  message: string,
  conversationId: string | null,
  onEvent: (e: ChatEvent) => void,
  signal?: AbortSignal,
  extra?: { image?: ImagePayload; channel?: "web" | "widget" },
): Promise<void> {
  const session = loadSession();
  const res = await fetch("/api/chat/stream", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(session ? { Authorization: `Bearer ${session.token}` } : {}),
    },
    body: JSON.stringify({ message, conversation_id: conversationId, ...extra }),
    signal,
  });
  if (res.status === 401) onUnauthorized();
  if (!res.ok || !res.body) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* ignore */
    }
    throw new ApiError(res.status, detail);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const frame = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      const data = frame
        .split("\n")
        .filter((l) => l.startsWith("data: "))
        .map((l) => l.slice(6))
        .join("\n");
      if (data) onEvent(JSON.parse(data) as ChatEvent);
    }
  }
}
