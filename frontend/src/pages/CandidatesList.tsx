import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Empty, ErrorBox, Loading, PageHeader, Pagination, inputClass, orUnknown } from "../components/ui";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";

const PAGE = 25;

export default function CandidatesList() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [contact, setContact] = useState(false);
  const [offset, setOffset] = useState(0);
  const { data, error, loading, reload } = useAsync(
    () => api.candidates.list({ q, status, include_contact: contact, offset, limit: PAGE }),
    [q, status, contact, offset],
  );

  return (
    <>
      <PageHeader title="Candidates" subtitle="Contact details are hidden unless you ask for them; each reveal is recorded in the audit log." />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <input
          aria-label="Search candidates"
          placeholder="Search skills or text"
          className={`${inputClass} max-w-xs`}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setOffset(0);
          }}
        />
        <select
          aria-label="Status"
          className={`${inputClass} max-w-[12rem]`}
          value={status}
          onChange={(e) => {
            setStatus(e.target.value);
            setOffset(0);
          }}
        >
          <option value="">All statuses</option>
          <option value="extracted">Extracted</option>
          <option value="needs_review">Needs review</option>
        </select>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={contact}
            onChange={(e) => {
              setContact(e.target.checked);
              setOffset(0);
            }}
          />
          Show contact details
        </label>
      </div>
      {contact && (
        <p role="note" className="mb-3 rounded-md bg-amber-50 p-2 text-xs text-amber-900">
          Personal contact details are shown and this access is logged. Close them when you are done.
        </p>
      )}
      {loading && <Loading />}
      {error && <ErrorBox error={error} onRetry={reload} />}
      {data && data.items.length === 0 && <Empty>No candidates match. Upload resumes to build the pool.</Empty>}
      {data && data.items.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="min-w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Candidate</th>
                {contact && <th className="px-3 py-2">Email</th>}
                {contact && <th className="px-3 py-2">Phone</th>}
                <th className="px-3 py-2">Experience</th>
                <th className="px-3 py-2">Education</th>
                <th className="px-3 py-2">Top skills</th>
                <th className="px-3 py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.items.map((c) => (
                <tr key={c.id}>
                  <td className="px-3 py-2">
                    <Link className="font-medium text-indigo-700 hover:underline" to={`/candidates/${c.id}`}>
                      {c.name ?? `Candidate ${c.id.slice(0, 8)}`}
                    </Link>
                    {c.possible_duplicate_of.length > 0 && <Badge tone="amber">possible duplicate</Badge>}
                  </td>
                  {contact && <td className="px-3 py-2">{orUnknown(c.email)}</td>}
                  {contact && <td className="px-3 py-2">{orUnknown(c.phone)}</td>}
                  <td className="px-3 py-2">{orUnknown(c.experience_years, " yrs")}</td>
                  <td className="px-3 py-2">{orUnknown(c.highest_education)}</td>
                  <td className="px-3 py-2">{c.skills.slice(0, 5).join(", ") || "unknown"}</td>
                  <td className="px-3 py-2">
                    <Badge tone={c.status === "needs_review" ? "amber" : "green"}>{c.status.replace("_", " ")}</Badge>
                  </td>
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
