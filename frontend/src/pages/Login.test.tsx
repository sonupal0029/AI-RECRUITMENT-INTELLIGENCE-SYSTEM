import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { tokenStore } from "../services/api";
import {
  errorResponse,
  jsonResponse,
  renderApp,
} from "../test/helpers";
import type { AuthTokenResponse } from "../types/api";

const fetchMock = vi.fn();

const testUser = {
  id: "user-1",
  email: "admin@example.com",
  full_name: "Test Admin",
  role: "admin" as const,
  permissions: ["admin:users", "jobs:read"] as const,
  must_change_password: false,
};

const authResponse: AuthTokenResponse = {
  access_token: "access-good",
  token_type: "bearer",
  expires_in: 900,
  user: {
    ...testUser,
    permissions: [...testUser.permissions],
  },
};

beforeEach(() => {
  fetchMock.mockReset();
  tokenStore.clear();
  vi.stubGlobal("fetch", fetchMock);
});

describe("login", () => {
  it("shows the login page and rejects invalid credentials", async () => {
    fetchMock.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);

      if (url.includes("/auth/refresh")) {
        return errorResponse(401, "unauthorized", "No session");
      }

      if (url.includes("/auth/login")) {
        return errorResponse(401, "unauthorized", "Invalid email or password");
      }

      return errorResponse(404, "not_found", "Not found");
    });

    renderApp(<App />, { token: null });

    const emailInput = await screen.findByLabelText(/email/i);
    const passwordInput = await screen.findByLabelText(/password/i);
    const user = userEvent.setup();

    await user.type(emailInput, "admin@example.com");
    await user.type(passwordInput, "wrong-password");
    await user.click(screen.getByRole("button", { name: /sign in/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Invalid email or password",
    );
    expect(tokenStore.get()).toBeNull();
  });

  it("stores the access token after successful login and signs out", async () => {
    fetchMock.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);

      if (url.includes("/auth/refresh")) {
        return errorResponse(401, "unauthorized", "No session");
      }

      if (url.includes("/auth/login")) {
        return jsonResponse(authResponse);
      }

      if (url.includes("/auth/logout")) {
        return jsonResponse(null, 204);
      }

      return errorResponse(404, "not_found", "Not found");
    });

    renderApp(<App />, { token: null });

    const emailInput = await screen.findByLabelText(/email/i);
    const passwordInput = await screen.findByLabelText(/password/i);
    const user = userEvent.setup();

    await user.type(emailInput, "admin@example.com");
    await user.type(passwordInput, "correct-password");
    await user.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => {
      expect(tokenStore.get()).toBe("access-good");
    });

    expect(
      await screen.findByRole("heading", { name: "Dashboard" }),
    ).toBeInTheDocument();

    expect(screen.getByRole("note")).toHaveTextContent(
      "human recruiter makes every hiring decision",
    );

    await user.click(screen.getByRole("button", { name: /sign out/i }));

    await waitFor(() => {
      expect(tokenStore.get()).toBeNull();
    });

    expect(await screen.findByLabelText(/email/i)).toBeInTheDocument();
  });
});
