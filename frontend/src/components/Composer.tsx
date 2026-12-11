import { useRef, useState } from "react";

const ACCEPT = ".pdf,.docx,.txt,.md,.log,.csv,.json";

type Props = { busy: boolean; onSend: (file: File, message: string) => void };

export function Composer({ busy, onSend }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [message, setMessage] = useState("");
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const send = () => {
    if (!file || busy) return;
    onSend(file, message.trim());
    setFile(null);
    setMessage("");
    if (input.current) input.current.value = "";
  };

  return (
    <div
      className={`composer ${dragging ? "dragging" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]);
      }}
    >
      {file && (
        <div className="file-chip">
          📄 {file.name}
          <button className="link" onClick={() => setFile(null)} aria-label="Remove file">✕</button>
        </div>
      )}
      <div className="composer-row">
        <button onClick={() => input.current?.click()} disabled={busy} title="Attach a document">📎 Attach</button>
        <input ref={input} type="file" accept={ACCEPT} hidden onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <input
          className="grow"
          placeholder={file ? "Optional note, e.g. “this is for the Billing team”" : "Attach or drop a document to start"}
          value={message}
          disabled={busy}
          onChange={(e) => setMessage(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send()}
        />
        <button className="primary" disabled={!file || busy} onClick={send}>Send</button>
      </div>
      <p className="hint">PDF, Word (.docx) or text files. Nothing is created in Jira until you approve the draft.</p>
    </div>
  );
}
