import { useEffect, useState } from "react";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorBox,
  Loading,
  PageHeader,
  Pagination,
} from "../components/ui";
import { api } from "../services/api";
import type { Job, Page, ReportRecord } from "../types/api";

const PAGE_SIZE = 10;

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function reportLabel(type: ReportRecord["report_type"]): string {
  return type === "candidate_overview"
    ? "Candidate Overview"
    : "Job Matching";
}

export default function Reports() {
  const [reports, setReports] = useState<Page<ReportRecord> | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selectedJobId, setSelectedJobId] = useState("");
  const [offset, setOffset] = useState(0);
  const [refreshKey, setRefreshKey] = useState(0);
  const [loading, setLoading] = useState(true);
  const [jobsLoading, setJobsLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);
  const [actionError, setActionError] = useState<Error | null>(null);
  const [generating, setGenerating] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<string | null>(null);
  const [success, setSuccess] = useState("");

  useEffect(() => {
    let cancelled = false;

    setLoading(true);
    setError(null);

    api.reports
      .list({ offset, limit: PAGE_SIZE })
      .then((result) => {
        if (!cancelled) setReports(result);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err : new Error("Unable to load reports."));
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [offset, refreshKey]);

  useEffect(() => {
    let cancelled = false;

    api.jobs
      .list({ status: "active", limit: 200 })
      .then((result) => {
        if (!cancelled) setJobs(result.items);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setActionError(
            err instanceof Error ? err : new Error("Unable to load jobs."),
          );
        }
      })
      .finally(() => {
        if (!cancelled) setJobsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  async function generateReport(reportType: "candidate_overview" | "job_matching") {
    if (reportType === "job_matching" && !selectedJobId) {
      setActionError(new Error("Select a job before generating a Job Matching report."));
      return;
    }

    setGenerating(reportType);
    setActionError(null);
    setSuccess("");

    try {
      await api.reports.create({
        report_type: reportType,
        ...(reportType === "job_matching" ? { job_id: selectedJobId } : {}),
      });

      setSuccess(`${reportLabel(reportType)} report generated successfully.`);
      setOffset(0);
      setRefreshKey((value) => value + 1);
    } catch (err) {
      setActionError(
        err instanceof Error ? err : new Error("Report generation failed."),
      );
    } finally {
      setGenerating(null);
    }
  }

  async function downloadReport(report: ReportRecord) {
    setDownloading(report.id);
    setActionError(null);

    try {
      await api.reports.download(report.id);
    } catch (err) {
      setActionError(
        err instanceof Error ? err : new Error("Report download failed."),
      );
    } finally {
      setDownloading(null);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Reports"
        subtitle="Generate and download recruitment reports. Reports exclude candidate contact details."
      />

      <Card title="Generate a report">
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-lg border border-slate-200 p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="font-semibold text-slate-900">
                  Candidate Overview
                </h3>
                <p className="mt-1 text-sm text-slate-600">
                  Export a de-identified overview of the candidate pool as CSV.
                </p>
              </div>
              <Badge tone="indigo">CSV</Badge>
            </div>
            <Button
              className="mt-4"
              disabled={generating !== null}
              onClick={() => void generateReport("candidate_overview")}
            >
              {generating === "candidate_overview"
                ? "Generating…"
                : "Generate Candidate Overview"}
            </Button>
          </div>

          <div className="rounded-lg border border-slate-200 p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="font-semibold text-slate-900">Job Matching</h3>
                <p className="mt-1 text-sm text-slate-600">
                  Export matching results for a selected job as CSV.
                </p>
              </div>
              <Badge tone="indigo">CSV</Badge>
            </div>

            <label className="mt-4 block text-sm font-medium text-slate-700">
              Select active job
              <select
                value={selectedJobId}
                onChange={(event) => setSelectedJobId(event.target.value)}
                disabled={jobsLoading || generating !== null}
                className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">
                  {jobsLoading ? "Loading jobs…" : "Choose a job"}
                </option>
                {jobs.map((job) => (
                  <option key={job.id} value={job.id}>
                    {job.title}
                  </option>
                ))}
              </select>
            </label>

            <Button
              className="mt-3"
              disabled={generating !== null || jobsLoading || !selectedJobId}
              onClick={() => void generateReport("job_matching")}
            >
              {generating === "job_matching"
                ? "Generating…"
                : "Generate Job Matching"}
            </Button>
          </div>
        </div>
      </Card>

      {success && (
        <div
          role="status"
          className="rounded-md border border-green-200 bg-green-50 p-3 text-sm text-green-800"
        >
          {success}
        </div>
      )}

      {actionError && (
        <ErrorBox error={actionError} onRetry={() => setActionError(null)} />
      )}

      <Card title="Report history">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-slate-500">
            Previously generated reports
            {reports ? ` · ${reports.total} total` : ""}
          </p>
          <Button
            variant="secondary"
            disabled={loading}
            onClick={() => setRefreshKey((value) => value + 1)}
          >
            Refresh history
          </Button>
        </div>

        {loading && <Loading label="Loading report history…" />}
        {error && <ErrorBox error={error} onRetry={() => setRefreshKey((value) => value + 1)} />}

        {reports && !loading && !error && reports.items.length === 0 && (
          <Empty>No reports generated yet. Generate a report above to get started.</Empty>
        )}

        {reports && !loading && !error && reports.items.length > 0 && (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[650px] text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-3 py-3">Report</th>
                    <th className="px-3 py-3">Format</th>
                    <th className="px-3 py-3">Created</th>
                    <th className="px-3 py-3">Size</th>
                    <th className="px-3 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {reports.items.map((report) => (
                    <tr key={report.id} className="hover:bg-slate-50">
                      <td className="px-3 py-3">
                        <div className="font-medium text-slate-900">
                          {reportLabel(report.report_type)}
                        </div>
                        <div className="mt-1 max-w-xs truncate text-xs text-slate-500">
                          {report.filename}
                        </div>
                      </td>
                      <td className="px-3 py-3">
                        <Badge tone="green">{report.format.toUpperCase()}</Badge>
                      </td>
                      <td className="px-3 py-3 text-slate-600">
                        {new Date(report.created_at).toLocaleString()}
                      </td>
                      <td className="px-3 py-3 text-slate-600">
                        {formatBytes(report.file_size)}
                      </td>
                      <td className="px-3 py-3 text-right">
                        <Button
                          variant="secondary"
                          disabled={downloading !== null}
                          onClick={() => void downloadReport(report)}
                        >
                          {downloading === report.id ? "Downloading…" : "Download CSV"}
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <Pagination
              offset={reports.offset}
              limit={reports.limit}
              total={reports.total}
              onChange={setOffset}
            />
          </>
        )}
      </Card>
    </div>
  );
}
