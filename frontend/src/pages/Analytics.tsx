import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Badge,
  Card,
  ErrorBox,
  Loading,
  PageHeader,
} from "../components/ui";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";

const COLORS = [
  "#4f46e5",
  "#0d9488",
  "#2563eb",
  "#d97706",
  "#7c3aed",
  "#0891b2",
];

function EmptyChart() {
  return (
    <div className="flex h-56 items-center justify-center text-sm text-slate-500">
      No analytics data available yet.
    </div>
  );
}

export default function Analytics() {
  const { data, error, loading, reload } = useAsync(
    () => api.analytics.candidates(),
    [],
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Analytics"
        subtitle="Understand your candidate pool through aggregated recruitment insights."
      />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-500">
          Candidate pool analytics
        </p>
        <button
          type="button"
          onClick={() => void reload()}
          className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 shadow-sm hover:bg-slate-50"
        >
          Refresh analytics
        </button>
      </div>

      {loading && <Loading />}
      {error && <ErrorBox error={error} onRetry={reload} />}

      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Card title="Total candidates">
              <p className="text-3xl font-bold tracking-tight text-slate-900">
                {data.total_candidates}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Candidates included in analytics
              </p>
            </Card>

            <Card title="Skills identified">
              <p className="text-3xl font-bold tracking-tight text-slate-900">
                {data.top_skills.length}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Distinct skill categories in the top skills results
              </p>
            </Card>

            <Card title="Experience records">
              <p className="text-3xl font-bold tracking-tight text-slate-900">
                {data.experience_years.summary.n}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Candidates with known experience
              </p>
            </Card>

            <Card title="Experience unknown">
              <p className="text-3xl font-bold tracking-tight text-slate-900">
                {data.experience_years.unknown}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Kept separate from numeric experience
              </p>
            </Card>
          </div>

          <div className="grid gap-5 xl:grid-cols-2">
            <Card title="Most common skills">
              {data.top_skills.length === 0 ? (
                <EmptyChart />
              ) : (
                <div className="h-80 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={data.top_skills}
                      layout="vertical"
                      margin={{ top: 8, right: 24, bottom: 8, left: 12 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" horizontal={false} />
                      <XAxis type="number" allowDecimals={false} />
                      <YAxis
                        type="category"
                        dataKey="label"
                        width={110}
                        tick={{ fontSize: 12 }}
                      />
                      <Tooltip />
                      <Bar
                        dataKey="count"
                        name="Candidates"
                        fill="#4f46e5"
                        radius={[0, 5, 5, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>

            <Card title="Candidate education">
              {data.education.length === 0 ? (
                <EmptyChart />
              ) : (
                <div className="h-80 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={data.education}
                        dataKey="count"
                        nameKey="label"
                        cx="50%"
                        cy="48%"
                        outerRadius={105}
                        label={({ name, percent }) =>
                          `${name}: ${((percent ?? 0) * 100).toFixed(0)}%`
                        }
                      >
                        {data.education.map((item, index) => (
                          <Cell
                            key={item.label}
                            fill={COLORS[index % COLORS.length]}
                          />
                        ))}
                      </Pie>
                      <Tooltip />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>

            <Card title="Candidate status">
              {data.status.length === 0 ? (
                <EmptyChart />
              ) : (
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={data.status}
                      margin={{ top: 12, right: 16, bottom: 8, left: 0 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" vertical={false} />
                      <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                      <YAxis allowDecimals={false} />
                      <Tooltip />
                      <Bar
                        dataKey="count"
                        name="Candidates"
                        fill="#0d9488"
                        radius={[5, 5, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>

            <Card title="Experience distribution">
              <div className="mb-5 grid grid-cols-2 gap-4 sm:grid-cols-3">
                <div>
                  <p className="text-xs text-slate-500">Average years</p>
                  <p className="text-2xl font-semibold">
                    {data.experience_years.summary.mean?.toFixed(1) ?? "Unknown"}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Median years</p>
                  <p className="text-2xl font-semibold">
                    {data.experience_years.summary.median?.toFixed(1) ?? "Unknown"}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Unknown</p>
                  <p className="text-2xl font-semibold">
                    {data.experience_years.unknown}
                  </p>
                </div>
              </div>

              {data.experience_years.buckets.length === 0 ? (
                <EmptyChart />
              ) : (
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.experience_years.buckets}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} />
                      <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                      <YAxis allowDecimals={false} />
                      <Tooltip />
                      <Bar
                        dataKey="count"
                        name="Candidates"
                        fill="#2563eb"
                        radius={[5, 5, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>
          </div>

          <Card title="Analytics engine and data quality">
            <div className="flex flex-wrap items-center gap-3">
              <span className="text-sm text-slate-600">
                Processing engine:
              </span>
              <Badge>{data.engine.toUpperCase()}</Badge>
            </div>

            {data.warnings.length > 0 && (
              <ul className="mt-4 list-disc space-y-1 pl-5 text-sm text-amber-800">
                {data.warnings.map((warning, index) => (
                  <li key={`${index}-${warning}`}>{warning}</li>
                ))}
              </ul>
            )}

            <p className="mt-4 text-xs leading-5 text-slate-500">
              These insights support recruiter review and do not make hiring
              decisions. Missing information remains unknown rather than being
              interpreted as zero. Analytics exclude direct candidate contact
              information.
            </p>
          </Card>
        </>
      )}
    </div>
  );
}
