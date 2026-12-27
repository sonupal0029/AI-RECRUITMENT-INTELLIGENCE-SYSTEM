import { useEffect, useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Badge, Button, Card, ErrorBox, Field, Loading, PageHeader, inputClass } from "../components/ui";
import { api, ApiError } from "../services/api";
import type { EducationLevel, EmploymentType, Job, JobSuggestions, Weights } from "../types/api";

export const WEIGHT_KEYS: (keyof Weights)[] = ["skills", "semantic", "experience", "education", "certifications", "title"];
export const DEFAULT_WEIGHTS: Weights = { skills: 40, semantic: 25, experience: 20, education: 10, certifications: 5, title: 0 };

export interface FormState {
  title: string;
  description: string;
  department: string;
  location: string;
  remote_allowed: boolean;
  employment_type: EmploymentType;
  mandatory_skills: string;
  preferred_skills: string;
  min_experience_years: string;
  max_experience_years: string;
  min_education: EducationLevel | "";
  preferred_certifications: string;
  weights: Weights;
}

export const EMPTY_FORM: FormState = {
  title: "",
  description: "",
  department: "",
  location: "",
  remote_allowed: false,
  employment_type: "full_time",
  mandatory_skills: "",
  preferred_skills: "",
  min_experience_years: "",
  max_experience_years: "",
  min_education: "",
  preferred_certifications: "",
  weights: DEFAULT_WEIGHTS,
};

export const splitList = (s: string): string[] =>
  s
    .split(/[,\n]/)
    .map((x) => x.trim())
    .filter(Boolean);

const num = (s: string): number | null => (s.trim() === "" ? null : Number(s));
export const weightTotal = (w: Weights): number => WEIGHT_KEYS.reduce((sum, k) => sum + (Number.isFinite(w[k]) ? w[k] : 0), 0);

export function formFromJob(j: Job): FormState {
  return {
    title: j.title,
    description: j.description,
    department: j.department ?? "",
    location: j.location ?? "",
    remote_allowed: j.remote_allowed,
    employment_type: j.employment_type,
    mandatory_skills: j.mandatory_skills.join(", "),
    preferred_skills: j.preferred_skills.join(", "),
    min_experience_years: j.min_experience_years?.toString() ?? "",
    max_experience_years: j.max_experience_years?.toString() ?? "",
    min_education: j.min_education ?? "",
    preferred_certifications: j.preferred_certifications.join(", "),
    weights: j.weights,
  };
}

export function payloadFromForm(f: FormState) {
  return {
    title: f.title.trim(),
    description: f.description,
    department: f.department.trim() || null,
    location: f.location.trim() || null,
    remote_allowed: f.remote_allowed,
    employment_type: f.employment_type,
    mandatory_skills: splitList(f.mandatory_skills),
    preferred_skills: splitList(f.preferred_skills),
    min_experience_years: num(f.min_experience_years),
    max_experience_years: num(f.max_experience_years),
    min_education: f.min_education === "" ? null : f.min_education,
    preferred_certifications: splitList(f.preferred_certifications),
    weights: f.weights,
  };
}

export default function JobForm() {
  const { id } = useParams();
  const editing = id !== undefined;
  const navigate = useNavigate();
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [version, setVersion] = useState<number | null>(null);
  const [loading, setLoading] = useState(editing);
  const [loadError, setLoadError] = useState<Error | null>(null);
  const [saveError, setSaveError] = useState<ApiError | Error | null>(null);
  const [saving, setSaving] = useState(false);
  const [suggestions, setSuggestions] = useState<JobSuggestions | null>(null);
  const [analysing, setAnalysing] = useState(false);
  const [analyseError, setAnalyseError] = useState<Error | null>(null);

  useEffect(() => {
    if (!id) return;
    let cancelled = false;
    api.jobs
      .get(id)
      .then((j) => {
        if (cancelled) return;
        setForm(formFromJob(j));
        setVersion(j.version);
        setLoading(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setLoadError(e);
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [id]);

  const set = <K extends keyof FormState>(k: K, v: FormState[K]) => setForm((f) => ({ ...f, [k]: v }));
  const total = weightTotal(form.weights);
  const titleOk = form.title.trim().length >= 3;
  const canSave = total === 100 && titleOk && !saving;
  const conflict = saveError instanceof ApiError && saveError.code === "conflict";

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!canSave) return;
    setSaving(true);
    setSaveError(null);
    try {
      const body = payloadFromForm(form);
      const saved = editing && id && version !== null ? await api.jobs.update(id, { ...body, expected_version: version }) : await api.jobs.create(body);
      navigate(`/jobs/${saved.id}`);
    } catch (err) {
      setSaveError(err instanceof Error ? err : new Error(String(err)));
    } finally {
      setSaving(false);
    }
  }

  async function reloadLatest() {
    if (!id) return;
    const j = await api.jobs.get(id);
    setForm(formFromJob(j));
    setVersion(j.version);
    setSaveError(null);
  }

  async function analyse() {
    setAnalysing(true);
    setAnalyseError(null);
    try {
      setSuggestions(await api.jobs.analyze(form.description));
    } catch (e) {
      setAnalyseError(e instanceof Error ? e : new Error(String(e)));
    } finally {
      setAnalysing(false);
    }
  }

  function addSkills(key: "mandatory_skills" | "preferred_skills", skills: string[]) {
    const merged = [...new Set([...splitList(form[key]), ...skills])];
    setForm((f) => ({ ...f, [key]: merged.join(", ") }));
  }

  if (loading) return <Loading />;
  if (loadError) return <ErrorBox error={loadError} />;

  return (
    <>
      <PageHeader title={editing ? "Edit job" : "New job"} subtitle="Required skills and weights drive matching; unknown candidate data is never scored as zero." />
      <form onSubmit={submit} className="max-w-3xl space-y-4" aria-label="Job form">
        <Card>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Title" hint={titleOk || form.title === "" ? undefined : "At least 3 characters"}>
              <input className={inputClass} value={form.title} onChange={(e) => set("title", e.target.value)} required />
            </Field>
            <Field label="Department">
              <input className={inputClass} value={form.department} onChange={(e) => set("department", e.target.value)} />
            </Field>
            <Field label="Location">
              <input className={inputClass} value={form.location} onChange={(e) => set("location", e.target.value)} />
            </Field>
            <Field label="Employment type">
              <select className={inputClass} value={form.employment_type} onChange={(e) => set("employment_type", e.target.value as EmploymentType)}>
                <option value="full_time">Full time</option>
                <option value="part_time">Part time</option>
                <option value="contract">Contract</option>
                <option value="internship">Internship</option>
                <option value="freelance">Freelance</option>
              </select>
            </Field>
          </div>
          <label className="mt-3 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={form.remote_allowed} onChange={(e) => set("remote_allowed", e.target.checked)} />
            Remote allowed
          </label>
        </Card>

        <Card title="Description">
          <Field label="Job description">
            <textarea className={`${inputClass} h-40`} value={form.description} onChange={(e) => set("description", e.target.value)} />
          </Field>
          <div className="mt-2 flex items-center gap-3">
            <Button variant="secondary" onClick={analyse} disabled={analysing || form.description.trim().length < 20}>
              {analysing ? "Analysing…" : "Suggest requirements from description"}
            </Button>
            <span className="text-xs text-slate-500">Suggestions are never applied automatically.</span>
          </div>
          {analyseError && <div className="mt-2"><ErrorBox error={analyseError} /></div>}
          {suggestions && (
            <div className="mt-3 space-y-2 rounded-md bg-slate-50 p-3 text-sm" aria-label="Suggestions">
              <SuggestionRow label="Mandatory skills" items={suggestions.mandatory_skills} onAdd={() => addSkills("mandatory_skills", suggestions.mandatory_skills)} />
              <SuggestionRow label="Preferred skills" items={suggestions.preferred_skills} onAdd={() => addSkills("preferred_skills", suggestions.preferred_skills)} />
              {suggestions.unclassified_skills.length > 0 && (
                <p>
                  <span className="font-medium">Mentioned, unclear if required: </span>
                  {suggestions.unclassified_skills.join(", ")}
                </p>
              )}
              {(suggestions.min_experience_years !== null || suggestions.min_education !== null) && (
                <p className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">Detected:</span>
                  {suggestions.min_experience_years !== null && <Badge>{suggestions.min_experience_years}+ years</Badge>}
                  {suggestions.min_education !== null && <Badge>{suggestions.min_education}</Badge>}
                  <Button
                    variant="secondary"
                    onClick={() => {
                      if (suggestions.min_experience_years !== null) set("min_experience_years", String(suggestions.min_experience_years));
                      if (suggestions.min_education !== null) set("min_education", suggestions.min_education);
                    }}
                  >
                    Apply
                  </Button>
                </p>
              )}
              {suggestions.notes.map((n) => (
                <p key={n} className="text-xs text-slate-600">
                  {n}
                </p>
              ))}
            </div>
          )}
        </Card>

        <Card title="Requirements">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Mandatory skills" hint="Comma separated. A candidate missing one is flagged, not rejected.">
              <input className={inputClass} value={form.mandatory_skills} onChange={(e) => set("mandatory_skills", e.target.value)} />
            </Field>
            <Field label="Preferred skills" hint="Comma separated">
              <input className={inputClass} value={form.preferred_skills} onChange={(e) => set("preferred_skills", e.target.value)} />
            </Field>
            <Field label="Minimum experience (years)">
              <input type="number" min={0} max={50} step="0.5" className={inputClass} value={form.min_experience_years} onChange={(e) => set("min_experience_years", e.target.value)} />
            </Field>
            <Field label="Maximum experience (years)">
              <input type="number" min={0} max={50} step="0.5" className={inputClass} value={form.max_experience_years} onChange={(e) => set("max_experience_years", e.target.value)} />
            </Field>
            <Field label="Minimum education">
              <select className={inputClass} value={form.min_education} onChange={(e) => set("min_education", e.target.value as EducationLevel | "")}>
                <option value="">No requirement</option>
                <option value="diploma">Diploma</option>
                <option value="bachelors">Bachelor's</option>
                <option value="masters">Master's</option>
                <option value="doctorate">Doctorate</option>
              </select>
            </Field>
            <Field label="Preferred certifications" hint="Comma separated. Bonus only: lacking one never lowers a score.">
              <input className={inputClass} value={form.preferred_certifications} onChange={(e) => set("preferred_certifications", e.target.value)} />
            </Field>
          </div>
        </Card>

        <Card title="Scoring weights">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {WEIGHT_KEYS.map((k) => (
              <Field key={k} label={`Weight: ${k}`}>
                <input
                  type="number"
                  min={0}
                  max={100}
                  className={inputClass}
                  value={form.weights[k]}
                  onChange={(e) => set("weights", { ...form.weights, [k]: e.target.value === "" ? 0 : Number(e.target.value) })}
                />
              </Field>
            ))}
          </div>
          <p className={`mt-2 text-sm ${total === 100 ? "text-green-700" : "text-red-700"}`} role="status">
            Total: {total} / 100 {total !== 100 && "— weights must add up to exactly 100"}
          </p>
          <Button variant="secondary" className="mt-2" onClick={() => set("weights", DEFAULT_WEIGHTS)}>
            Reset to defaults
          </Button>
        </Card>

        {saveError && (
          <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            <p>{saveError.message}</p>
            {conflict && (
              <p className="mt-2">
                Someone else changed this job while you were editing.{" "}
                <Button variant="secondary" onClick={reloadLatest}>
                  Load the latest version (discards your edits)
                </Button>
              </p>
            )}
          </div>
        )}
        <div className="flex gap-2">
          <Button type="submit" disabled={!canSave}>
            {saving ? "Saving…" : editing ? "Save changes" : "Create job"}
          </Button>
          <Button variant="secondary" onClick={() => navigate(-1)}>
            Cancel
          </Button>
        </div>
      </form>
    </>
  );
}

function SuggestionRow({ label, items, onAdd }: { label: string; items: string[]; onAdd: () => void }) {
  if (items.length === 0) return null;
  return (
    <p className="flex flex-wrap items-center gap-2">
      <span className="font-medium">{label}:</span>
      {items.map((s) => (
        <Badge key={s}>{s}</Badge>
      ))}
      <Button variant="secondary" onClick={onAdd}>
        Add to form
      </Button>
    </p>
  );
}
