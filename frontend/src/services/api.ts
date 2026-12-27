
import type {
  CandidateAnalytics,
  CandidateDetailResponse,
  CandidateSummary,
  Job,
  JobInput,
  JobStatus,
  JobSuggestions,
  MatchSummary,
  Page,
  ParsedResume,
  UploadResult,
  JobAnalysisResponse,
  AuthTokenResponse,
  AuthUser,
  ChangePasswordInput,
  ReportRecord,
  ReportCreateInput,
} from "../types/api";

export const API_BASE: string = import.meta.env.VITE_API_BASE ?? "/api/v1";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

// Access tokens are intentionally held only in memory.
let accessToken: string | null = null;

export const tokenStore = {
  get: (): string | null => accessToken,
  set: (token: string) => {
    accessToken = token;
  },
  clear: () => {
    accessToken = null;
  },
};

let onUnauthorized: (() => void) | null = null;

export const setUnauthorizedHandler = (fn: (() => void) | null) => {
  onUnauthorized = fn;
};

type Query = Record<
  string,
  string | number | boolean | null | undefined | (string | number)[]
>;

export function toQuery(q: Query = {}): string {
  const params = new URLSearchParams();

  for (const [key, value] of Object.entries(q)) {
    if (value === undefined || value === null || value === "") continue;

    if (Array.isArray(value)) {
      value.forEach((item) => params.append(key, String(item)));
    } else {
      params.append(key, String(value));
    }
  }

  const result = params.toString();
  return result ? `?${result}` : "";
}

function parseApiError(status: number, body: unknown): ApiError {
  const error = (
    body as {
      error?: {
        code?: string;
        message?: string;
        details?: unknown;
      };
    } | null
  )?.error;

  return new ApiError(
    status,
    error?.code ?? "http_error",
    error?.message ?? `Request failed (${status})`,
    error?.details,
  );
}

async function rawRequest<T>(
  path: string,
  init: RequestInit = {},
  token?: string | null,
): Promise<T> {
  let response: Response;

  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      credentials: "include",
      headers: {
        Accept: "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...init.headers,
      },
    });
  } catch {
    throw new ApiError(
      0,
      "network_error",
      "Cannot reach the server. Check that the API is running.",
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const isJson = response.headers
    .get("content-type")
    ?.includes("application/json");

  const body: unknown = isJson
    ? await response.json().catch(() => null)
    : null;

  if (!response.ok) {
    throw parseApiError(response.status, body);
  }

  return body as T;
}

let refreshPromise: Promise<AuthTokenResponse | null> | null = null;

async function refreshAccessToken(): Promise<AuthTokenResponse | null> {
  if (refreshPromise) return refreshPromise;

  refreshPromise = (async () => {
    try {
      const result = await rawRequest<AuthTokenResponse>(
        "/auth/refresh",
        { method: "POST" },
        null,
      );

      tokenStore.set(result.access_token);
      return result;
    } catch {
      tokenStore.clear();
      return null;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

async function request<T>(
  path: string,
  init: RequestInit & { query?: Query; token?: string } = {},
): Promise<T> {
  const { query, token, headers, ...rest } = init;
  const requestPath = `${path}${toQuery(query)}`;
  const isAuthEndpoint = path.startsWith("/auth/");

  const auth = token !== undefined ? token : tokenStore.get();

  const requestInit: RequestInit = {
    ...rest,
    headers: {
      ...(headers ?? {}),
    },
  };

  try {
    return await rawRequest<T>(requestPath, requestInit, auth);
  } catch (error) {
    if (
      !(error instanceof ApiError) ||
      error.status !== 401 ||
      token !== undefined ||
      isAuthEndpoint
    ) {
      if (
        error instanceof ApiError &&
        error.status === 401 &&
        token === undefined &&
        !isAuthEndpoint
      ) {
        onUnauthorized?.();
      }
      throw error;
    }

    const refreshed = await refreshAccessToken();

    if (!refreshed) {
      onUnauthorized?.();
      throw error;
    }

    try {
      return await rawRequest<T>(
        requestPath,
        requestInit,
        refreshed.access_token,
      );
    } catch (retryError) {
      if (retryError instanceof ApiError && retryError.status === 401) {
        tokenStore.clear();
        onUnauthorized?.();
      }
      throw retryError;
    }
  }
}

async function downloadReportFile(reportId: string): Promise<void> {
  const path = `${API_BASE}/reports/${encodeURIComponent(reportId)}/download`;

  async function fetchFile(token: string | null): Promise<Response> {
    try {
      return await fetch(path, {
        method: "GET",
        credentials: "include",
        headers: {
          Accept: "text/csv",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
      });
    } catch {
      throw new ApiError(
        0,
        "network_error",
        "Cannot reach the server. Check that the API is running.",
      );
    }
  }

  let response = await fetchFile(tokenStore.get());

  if (response.status === 401) {
    const refreshed = await refreshAccessToken();

    if (!refreshed) {
      onUnauthorized?.();
      throw new ApiError(401, "unauthorized", "Your session has expired. Please sign in again.");
    }

    response = await fetchFile(refreshed.access_token);

    if (response.status === 401) {
      tokenStore.clear();
      onUnauthorized?.();
    }
  }

  if (!response.ok) {
    const isJson = response.headers.get("content-type")?.includes("application/json");
    const body: unknown = isJson ? await response.json().catch(() => null) : null;
    throw parseApiError(response.status, body);
  }

  const blob = await response.blob();
  const disposition = response.headers.get("content-disposition") ?? "";
  const match = disposition.match(/filename="?([^";]+)"?/i);
  const filename = match?.[1] ?? `report-${reportId}.csv`;
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");

  link.href = objectUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(objectUrl);
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  auth: {
    login: (email: string, password: string) =>
      rawRequest<AuthTokenResponse>(
        "/auth/login",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email, password }),
        },
        null,
      ).then((result) => {
        tokenStore.set(result.access_token);
        return result;
      }),

    refresh: refreshAccessToken,

    logout: async () => {
      try {
        await rawRequest<void>("/auth/logout", { method: "POST" }, null);
      } finally {
        tokenStore.clear();
      }
    },

    me: () => request<AuthUser>("/auth/me"),

    changePassword: (body: ChangePasswordInput) =>
      request<AuthTokenResponse>(
        "/auth/change-password",
        json("POST", body),
      ).then((result) => {
        tokenStore.set(result.access_token);
        return result;
      }),
  },

  /** Checks a token without storing it or triggering global logout. */
  checkToken: (token: string) =>
    request<Page<Job>>("/jobs", {
      token,
      query: { limit: 1 },
    }),

  jobs: {
    list: (
      q: {
        status?: JobStatus;
        q?: string;
        offset?: number;
        limit?: number;
      } = {},
    ) => request<Page<Job>>("/jobs", { query: q }),

    get: (id: string) => request<Job>(`/jobs/${id}`),

    create: (body: JobInput) =>
      request<Job>("/jobs", json("POST", body)),

    update: (
      id: string,
      body: Partial<JobInput> & { expected_version: number },
    ) => request<Job>(`/jobs/${id}`, json("PATCH", body)),

    archive: (id: string) =>
      request<Job>(`/jobs/${id}/archive`, { method: "POST" }),

    unarchive: (id: string) =>
      request<Job>(`/jobs/${id}/unarchive`, { method: "POST" }),

    remove: (id: string) =>
      request<void>(`/jobs/${id}`, { method: "DELETE" }),

    history: (id: string) =>
      request<Job[]>(`/jobs/${id}/history`),

    analyze: (description: string) =>
      request<JobSuggestions>(
        "/jobs/analyze",
        json("POST", { description }),
      ),

    match: (id: string) =>
      request<MatchSummary>(`/jobs/${id}/match`, { method: "POST" }),

    analysis: (id: string, limit = 10) =>
      request<JobAnalysisResponse>(`/jobs/${id}/analysis`, {
        query: { limit },
      }),
  },

  candidates: {
    list: (
      q: {
        status?: string;
        q?: string;
        include_contact?: boolean;
        offset?: number;
        limit?: number;
      } = {},
    ) => request<Page<CandidateSummary>>("/candidates", { query: q }),

    get: (id: string, includeContact = false) =>
      request<CandidateDetailResponse>(`/candidates/${id}`, {
        query: { include_contact: includeContact },
      }),

    // Contact details remain hidden by default.
    // Explicit requests are audited by the backend.
    profile: (id: string, includeContact = false) =>
      request<ParsedResume>(`/candidates/${id}/profile`, {
        query: { include_contact: includeContact },
      }),

    erase: (id: string) =>
      request<{ candidate_id: string; complete: boolean }>(
        `/candidates/${id}`,
        { method: "DELETE" },
      ),

    upload: (file: File) => {
      const form = new FormData();
      form.append("file", file);

      return request<UploadResult>("/resumes", {
        method: "POST",
        body: form,
      });
    },
  },

  reports: {
    list: (q: { offset?: number; limit?: number } = {}) =>
      request<Page<ReportRecord>>("/reports", { query: q }),

    create: (body: ReportCreateInput) =>
      request<ReportRecord>("/reports", json("POST", body)),

    download: (reportId: string) => downloadReportFile(reportId),
  },

  analytics: {
    candidates: () =>
      request<CandidateAnalytics>("/analytics/candidates"),
  },
};
