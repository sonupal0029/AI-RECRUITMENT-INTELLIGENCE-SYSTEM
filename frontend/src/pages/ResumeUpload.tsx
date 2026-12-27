import { useRef, useState, type DragEvent } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, PageHeader } from "../components/ui";
import { api } from "../services/api";
import type { UploadResult } from "../types/api";

const ACCEPT = ".pdf,.docx,.txt,.png,.jpg,.jpeg";
const TONES: Record<string, "green" | "amber" | "red" | "slate"> = { extracted: "green", needs_review: "amber", duplicate: "slate", failed: "red" };

interface Row {
  file: File;
  state: "queued" | "uploading" | "done";
  result?: UploadResult;
  error?: string;
}

export default function ResumeUpload() {
  const [rows, setRows] = useState<Row[]>([]);
  const [running, setRunning] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  function add(files: FileList | File[]) {
    const list = Array.from(files).map((file): Row => ({ file, state: "queued" }));
    setRows((r) => [...r, ...list]);
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    add(e.dataTransfer.files);
  }

  async function run() {
    setRunning(true);
    // One file at a time so a failure never hides the other results and the server is not flooded.
    for (let i = 0; i < rows.length; i++) {
      const row = rows[i];
      if (!row || row.state !== "queued") continue;
      setRows((r) => r.map((x, n) => (n === i ? { ...x, state: "uploading" } : x)));
      try {
        const result = await api.candidates.upload(row.file);
        setRows((r) => r.map((x, n) => (n === i ? { ...x, state: "done", result } : x)));
      } catch (e) {
        setRows((r) => r.map((x, n) => (n === i ? { ...x, state: "done", error: e instanceof Error ? e.message : "Upload failed" } : x)));
      }
    }
    setRunning(false);
  }

  const queued = rows.filter((r) => r.state === "queued").length;

  return (
    <>
      <PageHeader title="Upload resumes" subtitle="PDF, DOCX, TXT or image files. Each file is checked for duplicates and parsed; nothing is rejected automatically." />
      <Card>
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={onDrop}
          className="flex flex-col items-center gap-2 rounded-md border-2 border-dashed border-slate-300 p-8 text-sm text-slate-600"
        >
          <p>Drag files here, or</p>
          <input ref={input} type="file" multiple accept={ACCEPT} hidden aria-label="Choose files" onChange={(e) => e.target.files && add(e.target.files)} />
          <Button variant="secondary" onClick={() => input.current?.click()}>
            Choose files
          </Button>
          <p className="text-xs text-slate-500">Resumes contain personal data. Only upload files you are authorised to process.</p>
        </div>
      </Card>
      {rows.length > 0 && (
        <div className="mt-4 space-y-3">
          <div className="flex gap-2">
            <Button disabled={running || queued === 0} onClick={run}>
              {running ? "Uploading…" : `Upload ${queued} file(s)`}
            </Button>
            <Button variant="secondary" disabled={running} onClick={() => setRows([])}>
              Clear list
            </Button>
          </div>
          <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white">
            {rows.map((r, i) => (
              <li key={`${r.file.name}-${i}`} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
                <span className="font-medium">{r.file.name}</span>
                <span className="flex flex-wrap items-center gap-2">
                  {r.state === "queued" && <Badge>queued</Badge>}
                  {r.state === "uploading" && <Badge tone="indigo">uploading…</Badge>}
                  {r.error && <Badge tone="red">{r.error}</Badge>}
                  {r.result && (
                    <>
                      <Badge tone={TONES[r.result.status] ?? "slate"}>{r.result.status.replace("_", " ")}</Badge>
                      {r.result.candidate_id && (
                        <Link className="text-indigo-700 underline" to={`/candidates/${r.result.candidate_id}`}>
                          view
                        </Link>
                      )}
                      {r.result.possible_duplicates.length > 0 && <Badge tone="amber">possible duplicate — check before treating as separate</Badge>}
                      {r.result.warnings.map((w) => (
                        <span key={w} className="text-xs text-amber-800">
                          {w}
                        </span>
                      ))}
                      {r.result.error && <span className="text-xs text-red-700">{r.result.error}</span>}
                    </>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}
