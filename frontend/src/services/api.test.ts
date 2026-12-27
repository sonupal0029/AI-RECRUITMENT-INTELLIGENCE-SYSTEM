import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, setUnauthorizedHandler, toQuery, tokenStore } from "./api";
import { errorResponse, jsonResponse } from "../test/helpers";

const fetchMock = vi.fn();
beforeEach(() => vi.stubGlobal("fetch", fetchMock));
afterEach(() => {
  fetchMock.mockReset();
  setUnauthorizedHandler(null);
});

describe("toQuery", () => {
  it("drops empty values, repeats arrays and encodes", () => {
    expect(toQuery({ a: "x y", b: "", c: null, d: undefined, e: [1, 2], f: false })).toBe("?a=x+y&e=1&e=2&f=false");
    expect(toQuery({})).toBe("");
  });
});

describe("request", () => {
  it("sends the bearer token and parses JSON", async () => {
    tokenStore.set("secret");
    fetchMock.mockResolvedValue(jsonResponse({ items: [], total: 0, offset: 0, limit: 20 }));
    await api.jobs.list({ q: "dev" });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/jobs?q=dev");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer secret");
  });

  it("maps the error envelope to ApiError", async () => {
    fetchMock.mockResolvedValue(errorResponse(409, "conflict", "Job was changed"));
    await expect(api.jobs.update("1", { expected_version: 1 })).rejects.toMatchObject({ status: 409, code: "conflict", message: "Job was changed" });
  });

  it("calls the unauthorized handler on 401 for stored tokens", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    tokenStore.set("old");
    fetchMock.mockResolvedValue(errorResponse(401, "unauthorized", "no"));
    await expect(api.jobs.list()).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledOnce();
  });

  it("does not trigger logout when merely checking a candidate token", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    fetchMock.mockResolvedValue(errorResponse(401, "unauthorized", "no"));
    await expect(api.checkToken("bad")).rejects.toMatchObject({ status: 401 });
    expect(handler).not.toHaveBeenCalled();
    expect(tokenStore.get()).toBeNull();
  });

  it("reports an unreachable server clearly", async () => {
    fetchMock.mockRejectedValue(new TypeError("failed"));
    await expect(api.jobs.list()).rejects.toMatchObject({ code: "network_error" });
  });

  it("handles 204 with no body", async () => {
    fetchMock.mockResolvedValue(jsonResponse(null, 204));
    await expect(api.jobs.remove("1")).resolves.toBeUndefined();
  });

  it("uploads as multipart without forcing a content type", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ filename: "a.txt", status: "extracted", candidate_id: "c", created: true, possible_duplicates: [], warnings: [], error: null }, 201));
    await api.candidates.upload(new File(["hi"], "a.txt"));
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(init.body).toBeInstanceOf(FormData);
    expect((init.headers as Record<string, string>)["Content-Type"]).toBeUndefined();
  });
});
