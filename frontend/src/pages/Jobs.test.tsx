import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import JobDetail from "./JobDetail";
import JobsList from "./JobsList";
import { DEFAULT_WEIGHTS } from "./JobForm";
import { errorResponse, jsonResponse, page, renderApp } from "../test/helpers";

const fetchMock = vi.fn();
beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

const job = (o: object = {}) => ({
  id: "j1", title: "Backend Engineer", description: "Build APIs", department: "Eng", location: "Pune", remote_allowed: true, employment_type: "full_time",
  mandatory_skills: ["python"], preferred_skills: ["docker"], min_experience_years: null, max_experience_years: null, min_education: null,
  preferred_certifications: [], weights: DEFAULT_WEIGHTS, version: 1, status: "active", created_by: null, updated_by: null,
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-02T00:00:00Z", ...o,
});

describe("JobsList", () => {
  it("lists jobs and passes filters to the API", async () => {
    fetchMock.mockImplementation(async () => jsonResponse(page([job()])));
    renderApp(<JobsList />);
    expect(await screen.findByText("Backend Engineer")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Status"), "archived");
    await screen.findByText("Backend Engineer");
    expect(fetchMock.mock.calls.some((c) => (c[0] as string).includes("status=archived"))).toBe(true);
  });

  it("shows an error with retry when the API fails", async () => {
    fetchMock.mockResolvedValueOnce(errorResponse(500, "internal_error", "Something went wrong")).mockImplementation(async () => jsonResponse(page([job()])));
    renderApp(<JobsList />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Backend Engineer")).toBeInTheDocument();
  });
});

describe("JobDetail", () => {
  const ui = (
    <Routes>
      <Route path="/jobs/:id" element={<JobDetail />} />
      <Route path="/jobs" element={<p>jobs list</p>} />
    </Routes>
  );
  function mockApi() {
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/match")) return jsonResponse({ job_id: "j1", job_version: 1, candidates_scored: 7, candidates_needing_review: 2, embedder: "lexical-hash-v1", engine_version: "1" });
      if (url.endsWith("/history")) return jsonResponse([job()]);
      if (init?.method === "DELETE") return jsonResponse(null, 204);
      return jsonResponse(job());
    });
  }

  it("runs matching and reports flagged-for-review counts", async () => {
    mockApi();
    renderApp(ui, { route: "/jobs/j1" });
    await userEvent.click(await screen.findByRole("button", { name: "Run matching" }));
    expect(await screen.findByText(/Scored 7 candidate\(s\); 2 need review/)).toBeInTheDocument();
  });

  it("only deletes after confirmation", async () => {
    mockApi();
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    renderApp(ui, { route: "/jobs/j1" });
    const del = await screen.findByRole("button", { name: "Delete" });
    await userEvent.click(del);
    expect(fetchMock.mock.calls.some((c) => (c[1] as RequestInit | undefined)?.method === "DELETE")).toBe(false);
    await userEvent.click(del);
    expect(await screen.findByText("jobs list")).toBeInTheDocument();
    expect(confirm).toHaveBeenCalledTimes(2);
  });

  it("disables matching on archived jobs", async () => {
    fetchMock.mockImplementation(async (url: string) => (url.endsWith("/history") ? jsonResponse([]) : jsonResponse(job({ status: "archived" }))));
    renderApp(ui, { route: "/jobs/j1" });
    expect(await screen.findByRole("button", { name: "Run matching" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Unarchive" })).toBeEnabled();
  });
});
