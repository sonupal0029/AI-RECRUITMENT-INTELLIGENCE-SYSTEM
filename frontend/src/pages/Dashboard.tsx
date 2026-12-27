import { Link } from "react-router-dom";
import { Badge, Card, ErrorBox, Loading, PageHeader, formatDate } from "../components/ui";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";
import type { CountItem, Distribution } from "../types/api";

function Breakdown({ title, items = [] }: { title: string; items?: CountItem[] }) {
  return (
    <Card title={title}>
      {items.length === 0 ? (
        <p className="text-sm text-slate-500">No data available.</p>
      ) : (
        <ul className="space-y-3">
          {items.map((item) => (
            <li key={item.label} className="flex items-center justify-between gap-4 text-sm">
              <span className="text-slate-700">{item.label}</span>
              <span className="font-semibold tabular-nums text-slate-900">{item.count}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function ExperienceSummary({
  distribution = {
    summary: { n: 0, mean: null, median: null, minimum: null, maximum: null },
    unknown: 0,
    buckets: [],
  },
}: {
  distribution?: Distribution;
}) {
  const summary = distribution.summary;

  return (
    <Card title="Experience distribution">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <div>
          <p className="text-xs text-slate-500">Candidates with data</p>
          <p className="text-xl font-semibold">{summary.n}</p>
        </div>
        <div>
          <p className="text-xs text-slate-500">Average years</p>
          <p className="text-xl font-semibold">{summary.mean?.toFixed(1) ?? "Unknown"}</p>
        </div>
        <div>
          <p className="text-xs text-slate-500">Median years</p>
          <p className="text-xl font-semibold">{summary.median?.toFixed(1) ?? "Unknown"}</p>
        </div>
        <div>
          <p className="text-xs text-slate-500">Unknown values</p>
          <p className="text-xl font-semibold">{distribution.unknown}</p>
        </div>
      </div>

      <div className="mt-5 space-y-3">
        {distribution.buckets.map((bucket) => (
          <div key={bucket.label} className="flex justify-between gap-4 border-b border-slate-100 pb-2 text-sm">
            <span>{bucket.label}</span>
            <strong>{bucket.count}</strong>
          </div>
        ))}
      </div>
    </Card>
  );
}

export default function Dashboard() {
  const { data, error, loading, reload } = useAsync(
    async () => {
      const [jobs, candidates, review] = await Promise.all([
        api.jobs.list({ limit: 5 }),
        api.candidates.list({ limit: 1 }),
        api.candidates.list({ status: "needs_review", limit: 1 }),
      ]);
      return { jobs, candidates, review };
    },
    [],
  );

  const {
    data: analytics,
    error: analyticsError,
    loading: analyticsLoading,
    reload: reloadAnalytics,
  } = useAsync(() => api.analytics.candidates(), []);

  return (
    <>
      <PageHeader title="Dashboard" subtitle="Overview of open jobs and the candidate pool." />

      {loading && <Loading />}
      {error && <ErrorBox error={error} onRetry={reload} />}

      {data && (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-3">
            <Card title="Active jobs">
              <p className="text-3xl font-semibold">{data.jobs.total}</p>
            </Card>

            <Card title="Candidates">
              <p className="text-3xl font-semibold">{data.candidates.total}</p>
            </Card>

            <Card title="Resumes needing review">
              <p className="text-3xl font-semibold">{data.review.total}</p>
              <p className="mt-1 text-xs text-slate-500">
                Extraction was incomplete; a person should check these.
              </p>
            </Card>
          </div>

          <Card title="Recent jobs">
            {data.jobs.items.length === 0 ? (
              <p className="text-sm text-slate-500">
                No active jobs yet.{" "}
                <Link className="text-indigo-700 underline" to="/jobs/new">
                  Create one
                </Link>.
              </p>
            ) : (
              <ul className="divide-y divide-slate-100">
                {data.jobs.items.map((j) => (
                  <li key={j.id} className="flex items-center justify-between py-2 text-sm">
                    <Link className="font-medium text-indigo-700 hover:underline" to={`/jobs/${j.id}`}>
                      {j.title}
                    </Link>
                    <span className="flex items-center gap-2 text-slate-500">
                      <Badge>{j.employment_type.replace("_", " ")}</Badge>
                      {formatDate(j.updated_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-xl font-semibold text-slate-900">Candidate Analytics</h2>
                <p className="text-sm text-slate-500">
                  Aggregated insights from eligible candidate profiles.
                </p>
              </div>
              <button
                type="button"
                onClick={() => void reloadAnalytics()}
                className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Refresh analytics
              </button>
            </div>

            {analyticsLoading && <Loading />}

            {analyticsError && (
              <ErrorBox error={analyticsError} onRetry={reloadAnalytics} />
            )}

            {analytics && (
              <div className="space-y-4">
                <Card title="Analytics overview">
                  <div className="flex flex-wrap items-center justify-between gap-4">
                    <div>
                      <p className="text-sm text-slate-500">Candidates analyzed</p>
                      <p className="text-3xl font-semibold">{analytics.total_candidates}</p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-500">Analytics engine</p>
                      <Badge>{(analytics.engine ?? "unknown").toUpperCase()}</Badge>
                    </div>
                  </div>
                </Card>

                <div className="grid gap-4 md:grid-cols-2">
                  <Breakdown title="Top skills" items={analytics.top_skills} />
                  <Breakdown title="Education distribution" items={analytics.education} />
                  <Breakdown title="Candidate status breakdown" items={analytics.status} />
                  <ExperienceSummary distribution={analytics.experience_years} />
                </div>

                {(analytics.warnings ?? []).length > 0 && (
                  <Card title="Analytics warnings">
                    <ul className="list-disc space-y-1 pl-5 text-sm text-amber-800">
                      {analytics.warnings.map((warning, index) => (
                        <li key={`${index}-${warning}`}>{warning}</li>
                      ))}
                    </ul>
                  </Card>
                )}

                <p className="text-xs text-slate-500">
                  Analytics are decision-support information only. Unknown values are kept
                  separate rather than treated as zero.
                </p>
              </div>
            )}
          </section>
        </div>
      )}
    </>
  );
}
