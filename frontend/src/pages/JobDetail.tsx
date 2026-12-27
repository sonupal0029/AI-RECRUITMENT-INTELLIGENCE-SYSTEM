import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Badge,
  Button,
  Card,
  ErrorBox,
  Loading,
  PageHeader,
  formatDate,
  orUnknown,
} from "../components/ui";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";
import type { JobAnalysisResponse, MatchSummary } from "../types/api";

export default function JobDetail() {
  const { id = "" } = useParams();
  const navigate = useNavigate();

  const job = useAsync(() => api.jobs.get(id), [id]);
  const history = useAsync(() => api.jobs.history(id), [id]);

  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<Error | null>(null);
  const [match, setMatch] = useState<MatchSummary | null>(null);

  const [analysis, setAnalysis] = useState<JobAnalysisResponse | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [analysisError, setAnalysisError] = useState<Error | null>(null);
  const [topN, setTopN] = useState(10);

  async function act(fn: () => Promise<unknown>, after?: () => void) {
    setBusy(true);
    setActionError(null);

    try {
      await fn();
      after?.();
    } catch (e) {
      setActionError(e instanceof Error ? e : new Error(String(e)));
    } finally {
      setBusy(false);
    }
  }

  async function loadAnalysis(limit = topN) {
    setAnalysisLoading(true);
    setAnalysisError(null);

    try {
      const result = await api.jobs.analysis(id, limit);
      setAnalysis(result);
    } catch (e) {
      setAnalysisError(e instanceof Error ? e : new Error(String(e)));
    } finally {
      setAnalysisLoading(false);
    }
  }

  if (job.loading) return <Loading />;
  if (job.error) return <ErrorBox error={job.error} onRetry={job.reload} />;

  const j = job.data;
  if (!j) return null;

  const archived = j.status === "archived";

  // Defensive handling if the analysis response is incomplete.
  const analysisItems = Array.isArray(analysis?.items)
    ? analysis.items
    : [];

  const analysisTotal =
    typeof analysis?.total === "number"
      ? analysis.total
      : analysisItems.length;

  return (
    <>
      <PageHeader
        title={j.title}
        subtitle={`${j.department ?? "No department"} · ${j.location ?? "No location"}${j.remote_allowed ? " · remote ok" : ""}`}
        actions={
          <>
            <Link to={`/jobs/${j.id}/edit`}>
              <Button variant="secondary">Edit</Button>
            </Link>

            <Button
              variant="secondary"
              disabled={busy}
              onClick={() =>
                act(
                  () =>
                    archived
                      ? api.jobs.unarchive(j.id)
                      : api.jobs.archive(j.id),
                  job.reload,
                )
              }
            >
              {archived ? "Unarchive" : "Archive"}
            </Button>

            <Button
              variant="danger"
              disabled={busy}
              onClick={() => {
                if (
                  window.confirm(
                    `Delete "${j.title}"? Its match results will no longer be available.`,
                  )
                ) {
                  act(() => api.jobs.remove(j.id), () => navigate("/jobs"));
                }
              }}
            >
              Delete
            </Button>
          </>
        }
      />

      {actionError && (
        <div className="mb-4">
          <ErrorBox error={actionError} />
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card title="Status">
            <p className="flex items-center gap-2 text-sm">
              <Badge tone={archived ? "amber" : "green"}>{j.status}</Badge>
              <span>version {j.version}</span>
              <span className="text-slate-500">
                updated {formatDate(j.updated_at)}
              </span>
            </p>
          </Card>

          <Card title="Description">
            <p className="whitespace-pre-wrap text-sm">
              {j.description || "No description."}
            </p>
          </Card>

          <Card title="Requirements">
            <dl className="grid grid-cols-2 gap-y-2 text-sm">
              <dt className="text-slate-500">Mandatory skills</dt>
              <dd className="flex flex-wrap gap-1">
                {j.mandatory_skills.length
                  ? j.mandatory_skills.map((s) => (
                      <Badge key={s} tone="indigo">
                        {s}
                      </Badge>
                    ))
                  : "none set"}
              </dd>

              <dt className="text-slate-500">Preferred skills</dt>
              <dd className="flex flex-wrap gap-1">
                {j.preferred_skills.length
                  ? j.preferred_skills.map((s) => (
                      <Badge key={s}>{s}</Badge>
                    ))
                  : "none set"}
              </dd>

              <dt className="text-slate-500">Experience</dt>
              <dd>
                {j.min_experience_years === null &&
                j.max_experience_years === null
                  ? "no requirement"
                  : `${orUnknown(j.min_experience_years)} – ${j.max_experience_years ?? "any"} years`}
              </dd>

              <dt className="text-slate-500">Minimum education</dt>
              <dd>{j.min_education ?? "no requirement"}</dd>

              <dt className="text-slate-500">Preferred certifications</dt>
              <dd>{j.preferred_certifications.join(", ") || "none"}</dd>
            </dl>
          </Card>
        </div>

        <div className="space-y-4">
          <Card title="Matching">
            <p className="mb-2 text-xs text-slate-600">
              Scores every eligible candidate against this job. Candidates are
              flagged for review, never rejected automatically.
            </p>

            <Button
              disabled={busy || archived}
              onClick={() =>
                act(async () => {
                  const summary = await api.jobs.match(j.id);
                  setMatch(summary);
                  await loadAnalysis(topN);
                })
              }
            >
              {busy ? "Working…" : "Run matching"}
            </Button>

            {match && (
              <p role="status" className="mt-3 text-sm">
                Scored {match.candidates_scored} candidate(s);{" "}
                {match.candidates_needing_review} need review.
                {match.embedder && (
                  <span className="block text-xs text-slate-500">
                    Embedder: {match.embedder}
                  </span>
                )}
              </p>
            )}
          </Card>

          <Card title="Weights">
            <ul className="text-sm">
              {Object.entries(j.weights).map(([k, v]) => (
                <li key={k} className="flex justify-between">
                  <span className="capitalize">{k}</span>
                  <span>{v}</span>
                </li>
              ))}
            </ul>
          </Card>

          <Card title="History">
            {history.loading && <Loading />}

            {history.error && (
              <ErrorBox error={history.error} onRetry={history.reload} />
            )}

            {history.data && (
              <ul className="space-y-1 text-sm">
                {history.data.map((h) => (
                  <li key={h.version}>
                    v{h.version} — {formatDate(h.updated_at)}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>

      <div className="mt-4">
        <Card title="Candidate Analysis">
          <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
            <div>
              <p className="text-sm text-slate-600">
                Ranked candidates for job version {j.version}.
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Ranking is decision support only. The recruiter makes the final
                hiring decision.
              </p>
            </div>

            <div className="flex flex-wrap items-end gap-2">
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-slate-600">Top candidates</span>
                <select
                  className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                  value={topN}
                  onChange={(e) => {
                    const limit = Number(e.target.value);
                    setTopN(limit);

                    if (analysis) {
                      void loadAnalysis(limit);
                    }
                  }}
                >
                  {[5, 10, 20, 50, 100].map((n) => (
                    <option key={n} value={n}>
                      Top {n}
                    </option>
                  ))}
                </select>
              </label>

              <Button
                variant="secondary"
                disabled={analysisLoading}
                onClick={() => void loadAnalysis(topN)}
              >
                {analysisLoading ? "Loading…" : "Load analysis"}
              </Button>
            </div>
          </div>

          {analysisError && (
            <div className="mb-3">
              <ErrorBox error={analysisError} />
            </div>
          )}

          {analysisLoading && <Loading />}

          {analysis && !analysisLoading && (
            <>
              <p className="mb-3 text-sm text-slate-600">
                Showing {analysisItems.length} of {analysisTotal} scored
                candidate result(s).
              </p>

              {analysis.job_version !== j.version && (
                <p className="mb-3 text-sm text-amber-700">
                  These results are from job version {analysis.job_version}.
                  Refresh the analysis for the current version.
                </p>
              )}

              {analysisItems.length === 0 ? (
                <p className="text-sm text-slate-500">
                  No matching results are available yet. Run matching first.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
                    <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                      <tr>
                        <th className="px-3 py-3">Rank</th>
                        <th className="px-3 py-3">Candidate</th>
                        <th className="px-3 py-3">Match</th>
                        <th className="px-3 py-3">Confidence</th>
                        <th className="px-3 py-3">Status</th>
                        <th className="px-3 py-3">Scored at</th>
                      </tr>
                    </thead>

                    <tbody className="divide-y divide-slate-100">
                      {analysisItems.map((item, index) => (
                        <tr
                          key={item.candidate_id}
                          className="hover:bg-slate-50"
                        >
                          <td className="px-3 py-3 font-medium">
                            {index + 1}
                          </td>

                          <td className="px-3 py-3">
                            <Link
                              className="break-all font-medium text-indigo-600 hover:underline"
                              to={`/candidates/${item.candidate_id}`}
                            >
                              {item.candidate_id}
                            </Link>
                          </td>

                          <td className="px-3 py-3 font-semibold">
                            {item.match_percentage === null
                              ? "Not scored"
                              : `${item.match_percentage.toFixed(1)}%`}
                          </td>

                          <td className="px-3 py-3">
                            {item.confidence ?? "Unknown"}
                          </td>

                          <td className="px-3 py-3">
                            <Badge
                              tone={
                                item.candidate_status === "needs_review"
                                  ? "amber"
                                  : "green"
                              }
                            >
                              {item.candidate_status}
                            </Badge>
                          </td>

                          <td className="px-3 py-3 whitespace-nowrap">
                            {formatDate(item.scored_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </Card>
      </div>
    </>
  );
}
