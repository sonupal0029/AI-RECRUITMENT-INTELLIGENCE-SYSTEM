
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  Badge,
  Button,
  Card,
  ErrorBox,
  Loading,
  PageHeader,
  orUnknown,
} from "../components/ui";
import { useAsync } from "../hooks/useAsync";
import { api, ApiError } from "../services/api";
import type { CandidateDetailResponse } from "../types/api";

export default function CandidateDetail() {
  const { id = "" } = useParams();
  const navigate = useNavigate();

  const [contact, setContact] = useState(false);
  const [erasing, setErasing] = useState(false);
  const [eraseError, setEraseError] = useState<Error | null>(null);

  const summary = useAsync(
    () => api.candidates.get(id, contact),
    [id, contact],
  );

  const profileState = useAsync(
    () => api.candidates.profile(id, contact),
    [id, contact],
  );

  async function erase() {
    const label =
      summary.data?.profile?.contact?.name ?? "this candidate";

    if (
      !window.confirm(
        `Permanently erase ${label}? Their resume file, parsed profile and match evidence are removed and cannot be recovered.`,
      )
    ) {
      return;
    }

    setErasing(true);
    setEraseError(null);

    try {
      await api.candidates.erase(id);
      navigate("/candidates");
    } catch (e) {
      setEraseError(
        e instanceof ApiError && e.status === 403
          ? new Error(
              "Only an administrator can erase a candidate.",
            )
          : e instanceof Error
            ? e
            : new Error(String(e)),
      );
    } finally {
      setErasing(false);
    }
  }

  if (summary.loading && !summary.data) {
    return <Loading />;
  }

  if (summary.error) {
    return (
      <ErrorBox
        error={summary.error}
        onRetry={summary.reload}
      />
    );
  }

  const c = summary.data;

  if (!c) {
    return null;
  }

  const p = profileState.data ?? c.profile;

  const candidateContact = p.contact;
  const warnings = p.warnings ?? [];
  const skills = p.skills ?? [];
  const employment = p.employment ?? [];
  const education = p.education ?? [];
  const certifications = p.certifications ?? [];

  // The detail response type does not currently declare this field.
  // The backend/test response may include it at runtime.
  const possibleDuplicates = (
    c as CandidateDetailResponse & {
      possible_duplicate_of?: string[];
    }
  ).possible_duplicate_of ?? [];

  return (
    <>
      <PageHeader
        title={
          candidateContact?.name ??
          `Candidate ${c.id.slice(0, 8)}`
        }
        subtitle={`Added ${new Date(
          c.created_at,
        ).toLocaleDateString()}${
          c.retention_expires_at
            ? ` · kept until ${new Date(
                c.retention_expires_at,
              ).toLocaleDateString()}`
            : ""
        }`}
        actions={
          <>
            <Button
              variant="secondary"
              onClick={() => setContact((v) => !v)}
            >
              {contact
                ? "Hide contact details"
                : "Show contact details"}
            </Button>

            <Button
              variant="danger"
              disabled={erasing}
              onClick={erase}
            >
              Erase candidate
            </Button>
          </>
        }
      />

      {eraseError && (
        <div className="mb-4">
          <ErrorBox error={eraseError} />
        </div>
      )}

      {possibleDuplicates.length > 0 && (
        <div
          role="note"
          className="mb-4 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
        >
          Possible duplicate candidate detected. This candidate
          is not merged automatically.
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {warnings.length > 0 && (
            <Card title="Extraction warnings">
              <ul className="list-disc pl-5 text-sm text-amber-900">
                {warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            </Card>
          )}

          {profileState.error && (
            <ErrorBox
              error={profileState.error}
              onRetry={profileState.reload}
            />
          )}

          {p.summary && (
            <Card title="Summary">
              <p className="text-sm">{p.summary}</p>
            </Card>
          )}

          <Card title="Skills">
            {skills.length === 0 ? (
              <p className="text-sm text-slate-500">
                No skills were found. That means unknown, not
                that the candidate has none.
              </p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {skills.map((skill) => (
                  <Badge
                    key={`${skill.name}-${skill.category}`}
                  >
                    {skill.name}
                  </Badge>
                ))}
              </div>
            )}
          </Card>

          <Card title="Experience">
            {employment.length === 0 ? (
              <p className="text-sm text-slate-500">
                No employment history found (unknown).
              </p>
            ) : (
              <ul className="space-y-3">
                {employment.map((e, i) => (
                  <li
                    key={`${e.title ?? "role"}-${i}`}
                    className="border-b pb-3 last:border-0"
                  >
                    <div className="font-medium">
                      {e.title ?? "Untitled role"} ·{" "}
                      {e.company ?? "unknown company"}
                    </div>

                    <div className="text-sm text-slate-500">
                      {e.start ?? "?"} –{" "}
                      {e.is_current
                        ? "present"
                        : (e.end ?? "?")}
                      {e.months != null &&
                        ` (${e.months} months)`}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title="Education">
            {education.length === 0 ? (
              <p className="text-sm text-slate-500">
                No education history found (unknown).
              </p>
            ) : (
              <ul className="space-y-3">
                {education.map((e, i) => (
                  <li
                    key={`${e.degree ?? "education"}-${i}`}
                    className="border-b pb-3 last:border-0"
                  >
                    <div className="font-medium">
                      {e.degree ?? "Unknown degree"}
                      {e.field ? ` · ${e.field}` : ""}
                    </div>

                    <div className="text-sm text-slate-500">
                      {e.institution ?? "Unknown institution"}
                      {e.end_year != null &&
                        ` (${e.end_year})`}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {certifications.length > 0 && (
            <Card title="Certifications">
              <ul className="list-disc pl-5 text-sm">
                {certifications.map((certification) => (
                  <li key={certification.name}>
                    {certification.name}
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>

        <div className="space-y-4">
          <Card title="Overview">
            <dl className="grid grid-cols-2 gap-y-2 text-sm">
              <dt className="text-slate-500">Status</dt>
              <dd>
                <Badge
                  tone={
                    c.status === "needs_review"
                      ? "amber"
                      : "green"
                  }
                >
                  {c.status.replace("_", " ")}
                </Badge>
              </dd>

              <dt className="text-slate-500">Experience</dt>
              <dd>
                {orUnknown(p.total_experience_years, " yrs")}
              </dd>

              <dt className="text-slate-500">Education</dt>
              <dd>{orUnknown(p.highest_education)}</dd>

              <dt className="text-slate-500">Location</dt>
              <dd>{orUnknown(candidateContact?.location)}</dd>
            </dl>
          </Card>

          <Card title="Contact">
            {contact ? (
              <dl className="grid grid-cols-2 gap-y-2 text-sm">
                <dt className="text-slate-500">Email</dt>
                <dd className="break-all">
                  {orUnknown(candidateContact?.email)}
                </dd>

                <dt className="text-slate-500">Phone</dt>
                <dd>{orUnknown(candidateContact?.phone)}</dd>

                <dt className="text-slate-500">LinkedIn</dt>
                <dd className="break-all">
                  {orUnknown(candidateContact?.linkedin)}
                </dd>

                <dt className="text-slate-500">GitHub</dt>
                <dd className="break-all">
                  {orUnknown(candidateContact?.github)}
                </dd>
              </dl>
            ) : (
              <p className="text-sm text-slate-500">
                Hidden. Showing contact details is recorded
                in the audit log.
              </p>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
