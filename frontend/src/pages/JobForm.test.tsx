import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import JobForm, { DEFAULT_WEIGHTS, payloadFromForm, splitList, EMPTY_FORM, weightTotal } from "./JobForm";
import { errorResponse, jsonResponse, renderApp } from "../test/helpers";
import type { Job } from "../types/api";

const fetchMock = vi.fn();
beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

const job: Job = {
  id: "j1", title: "Backend Engineer", description: "d", department: null, location: null, remote_allowed: false, employment_type: "full_time",
  mandatory_skills: ["python"], preferred_skills: [], min_experience_years: 3, max_experience_years: null, min_education: null,
  preferred_certifications: [], weights: DEFAULT_WEIGHTS, version: 4, status: "active", created_by: null, updated_by: null,
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-02T00:00:00Z",
};

function ui() {
  return (
    <Routes>
      <Route path="/jobs/new" element={<JobForm />} />
      <Route path="/jobs/:id/edit" element={<JobForm />} />
      <Route path="/jobs/:id" element={<p>detail page</p>} />
    </Routes>
  );
}

describe("helpers", () => {
  it("splits lists on commas and newlines", () => expect(splitList(" a, b\n,c ,, ")).toEqual(["a", "b", "c"]));
  it("sums weights", () => expect(weightTotal(DEFAULT_WEIGHTS)).toBe(100));
  it("sends null, not 0 or empty string, for blank optional numbers", () => {
    const p = payloadFromForm({ ...EMPTY_FORM, title: "Dev" });
    expect(p.min_experience_years).toBeNull();
    expect(p.min_education).toBeNull();
    expect(p.department).toBeNull();
  });
});

describe("JobForm", () => {
  it("blocks saving until weights total exactly 100", async () => {
    renderApp(ui(), { route: "/jobs/new" });
    await userEvent.type(screen.getByLabelText("Title"), "Data Engineer");
    const save = screen.getByRole("button", { name: "Create job" });
    expect(save).toBeEnabled();
    const w = screen.getByLabelText("Weight: skills");
    await userEvent.clear(w);
    await userEvent.type(w, "50");
    expect(screen.getByRole("status")).toHaveTextContent("Total: 110");
    expect(save).toBeDisabled();
    await userEvent.clear(w);
    await userEvent.type(w, "40");
    expect(save).toBeEnabled();
  });

  it("creates a job and navigates to it", async () => {
    fetchMock.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/auth/refresh")) {
        return errorResponse(401, "unauthorized", "No session");
      }
      return jsonResponse({ ...job, id: "new1" }, 201);
    });

    renderApp(ui(), { route: "/jobs/new" });
    await userEvent.type(screen.getByLabelText("Title"), "Backend Engineer");
    await userEvent.type(screen.getByLabelText("Mandatory skills"), "python, sql");
    await userEvent.click(screen.getByRole("button", { name: "Create job" }));
    expect(await screen.findByText("detail page")).toBeInTheDocument();

    const jobRequest = fetchMock.mock.calls.find(
      ([url]) => String(url).endsWith("/api/v1/jobs"),
    ) as [string, RequestInit] | undefined;

    expect(jobRequest).toBeDefined();
    expect(jobRequest![0]).toBe("/api/v1/jobs");
    expect(JSON.parse(jobRequest![1].body as string).mandatory_skills).toEqual(["python", "sql"]);
  });

  it("sends expected_version when editing and offers recovery on a conflict", async () => {
    let updateAttempted = false;

    fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url.includes("/auth/refresh")) {
        return errorResponse(401, "unauthorized", "No session");
      }

      if (url.endsWith("/api/v1/jobs/j1") && method === "GET") {
        return updateAttempted
          ? jsonResponse({ ...job, title: "Changed elsewhere", version: 5 })
          : jsonResponse(job);
      }

      if (url.endsWith("/api/v1/jobs/j1") && method === "PATCH") {
        updateAttempted = true;
        return errorResponse(409, "conflict", "Job was modified");
      }

      return errorResponse(404, "not_found", "Not found");
    });

    renderApp(ui(), { route: "/jobs/j1/edit" });

    const title = await screen.findByLabelText("Title");
    const user = userEvent.setup();

    await user.clear(title);
    await user.type(title, "My edit");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => {
      const patch = fetchMock.mock.calls.find(
        ([url, init]) =>
          String(url).endsWith("/api/v1/jobs/j1") &&
          (init as RequestInit).method === "PATCH",
      ) as [string, RequestInit] | undefined;

      expect(patch).toBeDefined();
      expect(JSON.parse(patch![1].body as string).expected_version).toBe(4);
    });

    expect(await screen.findByRole("alert")).toHaveTextContent("changed this job");

    await user.click(screen.getByRole("button", { name: /Load the latest version/ }));

    await waitFor(() => {
      expect(screen.getByLabelText("Title")).toHaveValue("Changed elsewhere");
    });
  });

  it("shows suggestions without applying them until asked", async () => {
    fetchMock.mockImplementation(async () =>
      jsonResponse({ mandatory_skills: ["python"], preferred_skills: ["docker"], unclassified_skills: ["go"], min_experience_years: 5, max_experience_years: null, min_education: null, employment_type: null, remote_allowed: null, notes: [] }),
    );
    renderApp(ui(), { route: "/jobs/new" });
    await userEvent.type(screen.getByLabelText("Job description"), "We need a python developer with 5 years experience.");
    await userEvent.click(screen.getByRole("button", { name: /Suggest requirements/ }));
    await screen.findByLabelText("Suggestions");
    expect(screen.getByLabelText("Mandatory skills")).toHaveValue("");
    await userEvent.click(screen.getAllByRole("button", { name: "Add to form" })[0]!);
    expect(screen.getByLabelText("Mandatory skills")).toHaveValue("python");
    expect(screen.getByLabelText("Minimum experience (years)")).toHaveValue(null);
  });
});
