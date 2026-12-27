export type JobStatus = "active" | "archived" | "deleted";
export type EmploymentType =
  | "full_time"
  | "part_time"
  | "contract"
  | "internship"
  | "freelance";
export type EducationLevel =
  | "doctorate"
  | "masters"
  | "bachelors"
  | "diploma";

export interface Weights {
  skills: number;
  semantic: number;
  experience: number;
  education: number;
  certifications: number;
  title: number;
}

export interface Job {
  id: string;
  title: string;
  description: string;
  department: string | null;
  location: string | null;
  remote_allowed: boolean;
  employment_type: EmploymentType;
  mandatory_skills: string[];
  preferred_skills: string[];
  min_experience_years: number | null;
  max_experience_years: number | null;
  min_education: EducationLevel | null;
  preferred_certifications: string[];
  weights: Weights;
  version: number;
  status: JobStatus;
  created_by: string | null;
  updated_by: string | null;
  created_at: string;
  updated_at: string;
}

export type JobInput = Omit<
  Job,
  | "id"
  | "version"
  | "status"
  | "created_by"
  | "updated_by"
  | "created_at"
  | "updated_at"
>;

export interface JobSuggestions {
  mandatory_skills: string[];
  preferred_skills: string[];
  unclassified_skills: string[];
  min_experience_years: number | null;
  max_experience_years: number | null;
  min_education: EducationLevel | null;
  employment_type: EmploymentType | null;
  remote_allowed: boolean | null;
  notes: string[];
}

export interface Page<T> {
  items: T[];
  total: number;
  offset: number;
  limit: number;
}

export type ReportType = "candidate_overview" | "job_matching";

export interface ReportRecord {
  id: string;
  report_type: ReportType;
  format: string;
  job_id: string | null;
  filename: string;
  file_size: number;
  created_at: string;
  include_contact: false;
}

export interface ReportCreateInput {
  report_type: ReportType;
  job_id?: string;
}

export interface CandidateSummary {
  id: string;
  name: string | null;
  email: string | null;
  phone: string | null;
  location: string | null;
  status: string;
  skills: string[];
  experience_years: number | null;
  highest_education: string | null;
  possible_duplicate_of: string[];
  created_at: string;
  retention_expires_at: string | null;
}

export interface CandidateDetailResponse {
  id: string;
  status: string;
  profile: ParsedResume;
  created_at: string;
  retention_expires_at: string | null;
}

export interface UploadResult {
  filename: string;
  status: string;
  candidate_id: string | null;
  created: boolean;
  possible_duplicates: string[];
  warnings: string[];
  error: string | null;
}

export interface MatchSummary {
  job_id: string;
  job_version: number;
  candidates_scored: number;
  candidates_needing_review: number;
  embedder: string | null;
  engine_version: string | null;
}

export interface Skill {
  name: string;
  category: string;
  mentions: number;
  in_skills_section: boolean;
  evidence: string;
}

export interface Employment {
  title: string | null;
  company: string | null;
  start: string | null;
  end: string | null;
  is_current: boolean;
  months: number | null;
}

export interface Education {
  level: EducationLevel | null;
  degree: string | null;
  field: string | null;
  institution: string | null;
  end_year: number | null;
}

export interface ParsedResume {
  contact: {
    name: string | null;
    email: string | null;
    phone: string | null;
    location: string | null;
    linkedin: string | null;
    github: string | null;
  };
  summary: string | null;
  skills: Skill[];
  education: Education[];
  employment: Employment[];
  certifications: { name: string }[];
  languages: string[];
  warnings: string[];
  total_experience_years: number | null;
  stated_experience_years: number | null;
  highest_education: EducationLevel | null;
  unknown_fields: string[];
}

export interface CountItem {
  label: string;
  count: number;
  share: number | null;
}

export interface Distribution {
  buckets: CountItem[];
  unknown: number;
  summary: {
    n: number;
    mean: number | null;
    median: number | null;
    minimum: number | null;
    maximum: number | null;
  };
}

export interface CandidateAnalytics {
  engine: "pandas" | "spark";
  total_candidates: number;
  top_skills: CountItem[];
  experience_years: Distribution;
  education: CountItem[];
  status: CountItem[];
  warnings: string[];
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details: unknown;
  };
}
export interface JobAnalysisItem {
  candidate_id: string;
  match_percentage: number | null;
  confidence: string | null;
  candidate_status: string;
  scored_at: string;
  job_version: number;
}

export interface JobAnalysisResponse {
  job_id: string;
  job_version: number;
  total: number;
  limit: number;
  items: JobAnalysisItem[];
}
export type Role = "admin" | "recruiter" | "viewer";

export type Permission =
  | "jobs:read"
  | "jobs:write"
  | "candidates:read"
  | "candidates:upload"
  | "candidates:contact"
  | "candidates:erase"
  | "matching:run"
  | "rankings:read"
  | "rankings:export"
  | "analytics:read"
  | "agents:run"
  | "agents:read"
  | "reports:read"
  | "admin:users"
  | "admin:audit"
  | "admin:retention";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  permissions: Permission[];
  must_change_password: boolean;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: AuthUser;
}

export interface ChangePasswordInput {
  current_password: string;
  new_password: string;
}
