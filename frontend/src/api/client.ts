export type Health = {
  status: string;
  groq: { keys: number; invalid: number; rate_limited: number };
  jira_configured: boolean;
  jira_project: string;
  bug_type: string;
  feature_type: string;
};

export type Draft = Record<string, unknown> & {
  summary: string;
  priority: string | null;
  labels: string[];
  components: string[];
  source_quotes: string[];
};

export type Duplicate = { key: string; summary: string; status: string; url: string };

export type QuestionPayload = {
  type: "question";
  question: string;
  reason: string;
  options: { value: string; label: string }[];
};

export type ReviewPayload = {
  type: "review";
  kind: "bug" | "feature";
  issue_type: string;
  project_key: string;
  jira_configured: boolean;
  draft: Draft;
  duplicates: Duplicate[];
  allowed: { priorities: string[]; components: string[] };
  condensed: boolean;
  error: string | null;
};

export type InterruptPayload = QuestionPayload | ReviewPayload;

export type DonePayload = {
  outcome: "created" | "commented" | "cancelled" | "failed";
  result: string;
  issue_key: string | null;
  issue_url: string | null;
};

export type AgentEvent =
  | { event: "thread"; data: { thread_id: string } }
  | { event: "step"; data: { label: string } }
  | { event: "interrupt"; data: InterruptPayload }
  | { event: "done"; data: DonePayload }
  | { event: "error"; data: { message: string } };

export type ThreadState = {
  thread_id: string;
  file_name: string;
  status: "waiting" | "done" | "running";
  interrupt: InterruptPayload | null;
} & DonePayload;

async function errorText(res: Response): Promise<string> {
  try {
    const body = await res.json();
    return typeof body.detail === "string" ? body.detail : `Request failed (${res.status})`;
  } catch {
    return `Request failed (${res.status})`;
  }
}

export async function getHealth(): Promise<Health> {
  const res = await fetch("/api/health");
  if (!res.ok) throw new Error(await errorText(res));
  return res.json();
}

export async function uploadFile(file: File): Promise<{ file_id: string; file_name: string }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/files", { method: "POST", body: form });
  if (!res.ok) throw new Error(await errorText(res));
  return res.json();
}

export async function getThread(threadId: string): Promise<ThreadState | null> {
  const res = await fetch(`/api/threads/${threadId}`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(await errorText(res));
  return res.json();
}

async function stream(url: string, body: unknown, onEvent: (e: AgentEvent) => void): Promise<void> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify(body),
  });
  if (!res.ok || !res.body) throw new Error(await errorText(res));

  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      let name = "";
      let data = "";
      for (const line of block.split(/\r?\n/)) {
        if (line.startsWith("event:")) name = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (name && data) onEvent({ event: name, data: JSON.parse(data) } as AgentEvent);
    }
  }
}

export function startChat(
  body: { file_id: string; message: string; requested_by: string },
  onEvent: (e: AgentEvent) => void,
) {
  return stream("/api/chat", body, onEvent);
}

export function resumeThread(threadId: string, value: Record<string, unknown>, onEvent: (e: AgentEvent) => void) {
  return stream(`/api/threads/${threadId}/resume`, { value }, onEvent);
}
