import { useState } from "react";
import type { Draft, ReviewPayload } from "../api/client";

type Field = { key: string; label: string; type: "text" | "area" | "list" };

const BUG_FIELDS: Field[] = [
  { key: "summary", label: "Summary", type: "text" },
  { key: "environment", label: "Environment", type: "area" },
  { key: "steps_to_reproduce", label: "Steps to reproduce (one per line)", type: "list" },
  { key: "expected_result", label: "Expected result", type: "area" },
  { key: "actual_result", label: "Actual result", type: "area" },
];

const FEATURE_FIELDS: Field[] = [
  { key: "summary", label: "Summary", type: "text" },
  { key: "background", label: "Background", type: "area" },
  { key: "user_story", label: "User story", type: "area" },
  { key: "requirements", label: "Requirements (one per line)", type: "list" },
  { key: "acceptance_criteria", label: "Acceptance criteria (one per line)", type: "list" },
  { key: "out_of_scope", label: "Out of scope (one per line)", type: "list" },
];

export type ReviewAction =
  | { action: "approve"; draft: Draft }
  | { action: "regenerate"; feedback: string }
  | { action: "existing"; issue_key: string }
  | { action: "cancel" };

type Props = {
  payload: ReviewPayload;
  resolved?: string;
  busy: boolean;
  onAction: (a: ReviewAction, label: string) => void;
};

const toText = (v: unknown) => (Array.isArray(v) ? v.join("\n") : String(v ?? ""));
const toList = (s: string) => s.split("\n").map((l) => l.trim()).filter(Boolean);

export function ReviewCard({ payload, resolved, busy, onAction }: Props) {
  const fields = payload.kind === "bug" ? BUG_FIELDS : FEATURE_FIELDS;
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(fields.map((f) => [f.key, toText(payload.draft[f.key])])),
  );
  const [priority, setPriority] = useState(payload.draft.priority ?? "");
  const [labels, setLabels] = useState(payload.draft.labels.join(", "));
  const [components, setComponents] = useState<string[]>(payload.draft.components);
  const [feedback, setFeedback] = useState("");
  const [showFeedback, setShowFeedback] = useState(false);

  const locked = Boolean(resolved) || busy;
  const set = (key: string, v: string) => setValues((old) => ({ ...old, [key]: v }));

  const buildDraft = (): Draft => {
    const draft: Draft = { ...payload.draft };
    for (const f of fields) draft[f.key] = f.type === "list" ? toList(values[f.key]) : values[f.key].trim();
    draft.priority = priority || null;
    draft.labels = labels.split(",").map((l) => l.trim()).filter(Boolean);
    draft.components = components;
    return draft;
  };

  return (
    <section className="card review">
      <header className="card-head">
        <span className={`badge ${payload.kind}`}>{payload.issue_type}</span>
        <span className="muted">
          Review before it goes to {payload.project_key ? `Jira project ${payload.project_key}` : "Jira"}
        </span>
      </header>

      {payload.error && <p className="banner error">{payload.error}</p>}
      {payload.condensed && (
        <p className="banner info">The document was long, so it was condensed before drafting. Check the details.</p>
      )}

      {fields.map((f) => (
        <label key={f.key} className="field">
          <span>{f.label}</span>
          {f.type === "text" ? (
            <input value={values[f.key]} disabled={locked} onChange={(e) => set(f.key, e.target.value)} />
          ) : (
            <textarea
              rows={f.type === "list" ? Math.max(3, values[f.key].split("\n").length + 1) : 3}
              value={values[f.key]}
              disabled={locked}
              onChange={(e) => set(f.key, e.target.value)}
            />
          )}
        </label>
      ))}

      <div className="row">
        <label className="field">
          <span>Priority</span>
          <select value={priority} disabled={locked || !payload.allowed.priorities.length}
                  onChange={(e) => setPriority(e.target.value)}>
            <option value="">{payload.allowed.priorities.length ? "(project default)" : "(not available)"}</option>
            {payload.allowed.priorities.map((p) => <option key={p}>{p}</option>)}
          </select>
        </label>
        <label className="field grow">
          <span>Labels (comma-separated)</span>
          <input value={labels} disabled={locked} onChange={(e) => setLabels(e.target.value)} />
        </label>
      </div>

      {payload.allowed.components.length > 0 && (
        <fieldset className="field">
          <legend>Components</legend>
          <div className="chips">
            {payload.allowed.components.map((c) => (
              <label key={c} className="chip">
                <input type="checkbox" disabled={locked} checked={components.includes(c)}
                       onChange={(e) => setComponents(e.target.checked ? [...components, c] : components.filter((x) => x !== c))} />
                {c}
              </label>
            ))}
          </div>
        </fieldset>
      )}

      {payload.draft.source_quotes.length > 0 && (
        <details className="quotes">
          <summary>From the document ({payload.draft.source_quotes.length})</summary>
          {payload.draft.source_quotes.map((q, i) => <blockquote key={i}>{q}</blockquote>)}
        </details>
      )}

      {payload.duplicates.length > 0 && (
        <div className="duplicates">
          <h4>Similar issues already in Jira</h4>
          <ul>
            {payload.duplicates.map((d) => (
              <li key={d.key}>
                <a href={d.url} target="_blank" rel="noreferrer">{d.key}</a> {d.summary}
                <span className="muted"> · {d.status}</span>
                <button className="link" disabled={locked}
                        onClick={() => onAction({ action: "existing", issue_key: d.key }, `Added as a comment on ${d.key}`)}>
                  Add as comment instead
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {!payload.jira_configured && (
        <p className="banner info">Jira is not connected yet, so this draft can be reviewed but not created.</p>
      )}

      {resolved ? (
        <p className="resolved">✓ {resolved}</p>
      ) : (
        <>
          {showFeedback && (
            <label className="field">
              <span>What should change?</span>
              <textarea rows={2} value={feedback} disabled={busy} onChange={(e) => setFeedback(e.target.value)}
                        placeholder="e.g. mention it only happens on Safari" />
            </label>
          )}
          <div className="actions">
            <button className="primary" disabled={busy || !payload.jira_configured || !values.summary?.trim()}
                    onClick={() => onAction({ action: "approve", draft: buildDraft() }, `Approved`)}>
              Create {payload.issue_type} in Jira
            </button>
            {showFeedback ? (
              <button disabled={busy} onClick={() => onAction({ action: "regenerate", feedback }, "Asked for a new draft")}>
                Regenerate with feedback
              </button>
            ) : (
              <button disabled={busy} onClick={() => setShowFeedback(true)}>Regenerate…</button>
            )}
            <button className="ghost" disabled={busy} onClick={() => onAction({ action: "cancel" }, "Cancelled")}>
              Cancel
            </button>
          </div>
        </>
      )}
    </section>
  );
}
