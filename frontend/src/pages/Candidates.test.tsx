import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import CandidateDetail from "./CandidateDetail";
import CandidatesList from "./CandidatesList";
import { errorResponse, jsonResponse, page, renderApp } from "../test/helpers";

const fetchMock = vi.fn();
beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

const cand = (o: object = {}) => ({
  id: "abcdef123456", name: "Candidate One", email: null, phone: null, location: null, status: "extracted", skills: [], experience_years: null,
  highest_education: null, possible_duplicate_of: [], created_at: "2026-01-01T00:00:00Z", retention_expires_at: null, ...o,
});

describe("CandidatesList", () => {
  it("hides contact columns by default and shows unknown, never 0, for missing values", async () => {
    fetchMock.mockImplementation(async () => jsonResponse(page([cand()])));
    renderApp(<CandidatesList />);
    expect(await screen.findByText("Candidate One")).toBeInTheDocument();
    expect(screen.queryByText("Email")).not.toBeInTheDocument();
    expect(screen.getAllByText("unknown").length).toBeGreaterThanOrEqual(3);
    expect(screen.queryByText(/^0/)).not.toBeInTheDocument();
    expect((fetchMock.mock.calls[0] as [string])[0]).toContain("include_contact=false");
  });

  it("requests contact details only after the toggle and warns that it is logged", async () => {
    fetchMock.mockImplementation(async () => jsonResponse(page([cand({ email: "x@example.test", phone: "123" })])));
    renderApp(<CandidatesList />);
    await screen.findByText("Candidate One");
    await userEvent.click(screen.getByLabelText("Show contact details"));
    expect(await screen.findByText("x@example.test")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("logged");
    expect(fetchMock.mock.calls.some((c) => (c[0] as string).includes("include_contact=true"))).toBe(true);
  });

  it("shows an empty state", async () => {
    fetchMock.mockImplementation(async () => jsonResponse(page([])));
    renderApp(<CandidatesList />);
    expect(await screen.findByText(/No candidates match/)).toBeInTheDocument();
  });
});

describe("CandidateDetail", () => {
  const profile = { contact: {}, summary: null, skills: [], education: [], employment: [], certifications: [], languages: [], warnings: ["Dates unclear"], total_experience_years: null, stated_experience_years: null, highest_education: null, unknown_fields: [] };

  function mockApi(erase: () => Response) {
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (init?.method === "DELETE") return erase();
      if (url.includes("/profile")) return jsonResponse(profile);
      return jsonResponse(cand({ possible_duplicate_of: ["zzzzzzzz1111"] }));
    });
  }
  const ui = (
    <Routes>
      <Route path="/candidates/:id" element={<CandidateDetail />} />
      <Route path="/candidates" element={<p>list page</p>} />
    </Routes>
  );

  it("shows unknown-not-negative messaging, warnings and a duplicate notice without merging", async () => {
    mockApi(() => jsonResponse({}));
    renderApp(ui, { route: "/candidates/abcdef123456" });
    expect(await screen.findByText("Dates unclear")).toBeInTheDocument();
    expect(screen.getByText(/unknown, not that the candidate has none/)).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("not merged automatically");
  });

  it("does not erase when the confirmation is declined", async () => {
    mockApi(() => jsonResponse({}));
    vi.spyOn(window, "confirm").mockReturnValue(false);
    renderApp(ui, { route: "/candidates/abcdef123456" });
    await userEvent.click(await screen.findByRole("button", { name: "Erase candidate" }));
    expect(fetchMock.mock.calls.some((c) => (c[1] as RequestInit | undefined)?.method === "DELETE")).toBe(false);
  });

  it("explains a non-admin refusal", async () => {
    mockApi(() => errorResponse(403, "forbidden", "nope"));
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderApp(ui, { route: "/candidates/abcdef123456" });
    await userEvent.click(await screen.findByRole("button", { name: "Erase candidate" }));
    expect(await screen.findByText("Only an administrator can erase a candidate.")).toBeInTheDocument();
  });

  it("returns to the list after a successful erase", async () => {
    mockApi(() => jsonResponse({ candidate_id: "x", complete: true }));
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderApp(ui, { route: "/candidates/abcdef123456" });
    await userEvent.click(await screen.findByRole("button", { name: "Erase candidate" }));
    expect(await screen.findByText("list page")).toBeInTheDocument();
  });
});
