import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Empty, ErrorBox, Loading, PageHeader, Pagination, formatDate, inputClass } from "../components/ui";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";
import type { JobStatus } from "../types/api";

const PAGE = 20;

export default function JobsList() {
  const [status, setStatus] = useState<JobStatus>("active");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const { data, error, loading, reload } = useAsync(() => api.jobs.list({ status, q, offset, limit: PAGE }), [status, q, offset]);

  return (
    <>
      <PageHeader
        title="Jobs"
        actions={
          <Link to="/jobs/new">
            <Button>New job</Button>
          </Link>
        }
      />
      <div className="mb-4 flex flex-wrap gap-3">
        <input
          aria-label="Search jobs"
          placeholder="Search title or description"
          className={`${inputClass} max-w-xs`}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setOffset(0);
          }}
        />
        <select
          aria-label="Status"
          className={`${inputClass} max-w-[10rem]`}
          value={status}
          onChange={(e) => {
            setStatus(e.target.value as JobStatus);
            setOffset(0);
          }}
        >
          <option value="active">Active</option>
          <option value="archived">Archived</option>
        </select>
      </div>
      {loading && <Loading />}
      {error && <ErrorBox error={error} onRetry={reload} />}
      {data && data.items.length === 0 && <Empty>No {status} jobs match.</Empty>}
      {data && data.items.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="min-w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Title</th>
                <th className="px-3 py-2">Department</th>
                <th className="px-3 py-2">Location</th>
                <th className="px-3 py-2">Type</th>
                <th className="px-3 py-2">Updated</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.items.map((j) => (
                <tr key={j.id}>
                  <td className="px-3 py-2">
                    <Link className="font-medium text-indigo-700 hover:underline" to={`/jobs/${j.id}`}>
                      {j.title}
                    </Link>
                  </td>
                  <td className="px-3 py-2">{j.department ?? "—"}</td>
                  <td className="px-3 py-2">
                    {j.location ?? "—"}
                    {j.remote_allowed && <Badge tone="indigo">remote ok</Badge>}
                  </td>
                  <td className="px-3 py-2">{j.employment_type.replace("_", " ")}</td>
                  <td className="px-3 py-2">{formatDate(j.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && <Pagination offset={offset} limit={PAGE} total={data.total} onChange={setOffset} />}
    </>
  );
}
