import { useCallback, useEffect, useRef, useState } from "react";
import {
  getHealth, getThread, resumeThread, startChat, uploadFile,
  type AgentEvent, type DonePayload, type Health, type QuestionPayload, type ReviewPayload,
} from "./api/client";
import { Composer } from "./components/Composer";
import { ReviewCard, type ReviewAction } from "./components/ReviewCard";

type Item =
  | { id: number; kind: "user"; text: string; fileName: string }
  | { id: number; kind: "steps"; steps: string[]; active: boolean }
  | { id: number; kind: "question"; threadId: string; payload: QuestionPayload; resolved?: string }
  | { id: number; kind: "review"; threadId: string; payload: ReviewPayload; resolved?: string }
  | { id: number; kind: "result"; payload: DonePayload }
  | { id: number; kind: "error"; text: string };

type NewItem = Item extends infer T ? (T extends Item ? Omit<T, "id"> : never) : never;

const store = {
  get: (k: string) => { try { return localStorage.getItem(k) ?? ""; } catch { return ""; } },
  set: (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* storage unavailable */ } },
};

let nextId = 1;

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState(() => store.get("requestedBy"));
  const bottom = useRef<HTMLDivElement>(null);
  const restored = useRef(false); // StrictMode runs effects twice in dev; restore only once

  const push = useCallback((item: NewItem) => setItems((old) => [...old, { ...item, id: nextId++ } as Item]), []);

  const handler = useCallback((onThread?: (id: string) => void) => {
    let threadId = "";
    return (e: AgentEvent) => {
      if (e.event === "thread") {
        threadId = e.data.thread_id;
        store.set("lastThread", threadId);
        onThread?.(threadId);
      } else if (e.event === "step") {
        setItems((old) => {
          const last = old[old.length - 1];
          if (last?.kind === "steps" && last.active) {
            return [...old.slice(0, -1), { ...last, steps: [...last.steps, e.data.label] }];
          }
          return [...old, { id: nextId++, kind: "steps", steps: [e.data.label], active: true }];
        });
      } else {
        setItems((old) => old.map((i) => (i.kind === "steps" && i.active ? { ...i, active: false } : i)));
        if (e.event === "interrupt") {
          push(e.data.type === "review"
            ? { kind: "review", threadId, payload: e.data }
            : { kind: "question", threadId, payload: e.data });
        } else if (e.event === "done") {
          push({ kind: "result", payload: e.data });
          store.set("lastThread", "");
        } else if (e.event === "error") {
          push({ kind: "error", text: e.data.message });
        }
      }
    };
  }, [push]);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    try {
      await work();
    } catch (err) {
      push({ kind: "error", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
      setItems((old) => old.map((i) => (i.kind === "steps" && i.active ? { ...i, active: false } : i)));
    }
  };

  const send = (file: File, message: string) =>
    run(async () => {
      push({ kind: "user", text: message, fileName: file.name });
      push({ kind: "steps", steps: ["Uploading"], active: true });
      const uploaded = await uploadFile(file);
      await startChat({ file_id: uploaded.file_id, message, requested_by: name.trim() }, handler());
    });

  const resume = (itemId: number, threadId: string, value: Record<string, unknown>, label: string) => {
    setItems((old) => old.map((i) => (i.id === itemId ? { ...i, resolved: label } : i)));
    return run(() => resumeThread(threadId, value, handler()));
  };

  useEffect(() => {
    getHealth().then(setHealth).catch((e: Error) => setHealthError(e.message));
    const last = store.get("lastThread");
    if (last && !restored.current) {
      restored.current = true;
      getThread(last).then((t) => {
        if (t?.status === "waiting" && t.interrupt) {
          push({ kind: "user", text: "(restored after reload)", fileName: t.file_name });
          push(t.interrupt.type === "review"
            ? { kind: "review", threadId: t.thread_id, payload: t.interrupt }
            : { kind: "question", threadId: t.thread_id, payload: t.interrupt });
        }
      }).catch(() => store.set("lastThread", ""));
    }
  }, [push]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [items]);

  return (
    <div className="app">
      <header className="top">
        <h1>Doc to Jira</h1>
        <div className="status">
          {healthError && <span className="dot bad" title={healthError}>Backend offline</span>}
          {health && (
            <>
              <span className={`dot ${health.groq.keys - health.groq.invalid > 0 ? "ok" : "bad"}`}>
                Groq {health.groq.keys - health.groq.invalid}/{health.groq.keys} keys
              </span>
              <span className={`dot ${health.jira_configured ? "ok" : "warn"}`}>
                {health.jira_configured ? `Jira ${health.jira_project}` : "Jira not connected"}
              </span>
            </>
          )}
          <label className="name">
            Your name
            <input value={name} placeholder="for “Requested by”"
                   onChange={(e) => { setName(e.target.value); store.set("requestedBy", e.target.value); }} />
          </label>
        </div>
      </header>

      <main className="thread">
        {items.length === 0 && (
          <div className="empty">
            <h2>Turn a document into a Jira ticket</h2>
            <p>Attach a bug report or a feature request. The agent drafts a Bug or a Story, checks Jira for
              similar issues, and waits for your approval before creating anything.</p>
          </div>
        )}

        {items.map((item) => {
          switch (item.kind) {
            case "user":
              return (
                <div key={item.id} className="bubble user">
                  <div className="file-chip">📄 {item.fileName}</div>
                  {item.text && <p>{item.text}</p>}
                </div>
              );
            case "steps":
              return (
                <ul key={item.id} className="steps">
                  {item.steps.map((s, i) => (
                    <li key={i} className={item.active && i === item.steps.length - 1 ? "active" : "done"}>{s}</li>
                  ))}
                </ul>
              );
            case "question":
              return (
                <section key={item.id} className="card">
                  <p>{item.payload.question}</p>
                  {item.payload.reason && <p className="muted">{item.payload.reason}</p>}
                  {item.resolved ? <p className="resolved">✓ {item.resolved}</p> : (
                    <div className="actions">
                      {item.payload.options.map((o) => (
                        <button key={o.value} className="primary" disabled={busy}
                                onClick={() => resume(item.id, item.threadId, { kind: o.value }, o.label)}>
                          {o.label}
                        </button>
                      ))}
                      <button className="ghost" disabled={busy}
                              onClick={() => resume(item.id, item.threadId, { kind: "cancel" }, "Cancelled")}>Cancel</button>
                    </div>
                  )}
                </section>
              );
            case "review":
              return (
                <ReviewCard key={item.id} payload={item.payload} resolved={item.resolved} busy={busy}
                            onAction={(a: ReviewAction, label) => resume(item.id, item.threadId, a, label)} />
              );
            case "result":
              return <ResultCard key={item.id} result={item.payload} />;
            case "error":
              return <p key={item.id} className="banner error">{item.text}</p>;
          }
        })}
        <div ref={bottom} />
      </main>

      <Composer busy={busy} onSend={send} />
    </div>
  );
}

function ResultCard({ result }: { result: DonePayload }) {
  if ((result.outcome === "created" || result.outcome === "commented") && result.issue_key && result.issue_url) {
    return (
      <section className="card result ok">
        <p>
          {result.outcome === "created" ? "Created " : "Added a comment on "}
          <a href={result.issue_url} target="_blank" rel="noreferrer">{result.issue_key}</a>
        </p>
        {result.result.split("\n\n").slice(1).map((line, i) => <p key={i} className="muted">{line}</p>)}
      </section>
    );
  }
  return <section className={`card result ${result.outcome}`}><p>{result.result}</p></section>;
}
