import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { render } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ResumeUpload from "./ResumeUpload";
import { errorResponse, jsonResponse } from "../test/helpers";

const fetchMock = vi.fn();
beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

const result = (o: object) => ({ filename: "f", status: "extracted", candidate_id: "c1", created: true, possible_duplicates: [], warnings: [], error: null, ...o });

describe("ResumeUpload", () => {
  it("uploads each file and keeps going after one fails", async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(result({ status: "needs_review", warnings: ["No email found"] }), 201))
      .mockResolvedValueOnce(errorResponse(422, "extraction_failed", "Could not read this file"))
      .mockResolvedValueOnce(jsonResponse(result({ status: "extracted", possible_duplicates: ["c9"] }), 201));
    render(<MemoryRouter><ResumeUpload /></MemoryRouter>);
    const files = [new File(["a"], "a.pdf"), new File(["b"], "b.pdf"), new File(["c"], "c.pdf")];
    await userEvent.upload(screen.getByLabelText("Choose files"), files);
    await userEvent.click(screen.getByRole("button", { name: "Upload 3 file(s)" }));
    expect(await screen.findByText("Could not read this file")).toBeInTheDocument();
    expect(await screen.findByText("No email found")).toBeInTheDocument();
    expect(await screen.findByText(/possible duplicate/)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(screen.getByRole("button", { name: "Upload 0 file(s)" })).toBeDisabled();
  });

  it("uploads only the new files when more are added after a first batch", async () => {
    fetchMock.mockImplementation(async () => jsonResponse(result({}), 201));
    render(<MemoryRouter><ResumeUpload /></MemoryRouter>);
    const input = screen.getByLabelText("Choose files");
    await userEvent.upload(input, new File(["a"], "a.pdf"));
    await userEvent.click(screen.getByRole("button", { name: "Upload 1 file(s)" }));
    await screen.findByText("extracted");
    await userEvent.upload(input, new File(["b"], "b.pdf"));
    await userEvent.click(screen.getByRole("button", { name: "Upload 1 file(s)" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  });
});
