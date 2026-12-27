import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider } from "../auth/AuthContext";
import { tokenStore } from "../services/api";

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

export const errorResponse = (status: number, code: string, message: string) => jsonResponse({ error: { code, message, details: null } }, status);

export function renderApp(ui: ReactElement, { route = "/", token = "t" }: { route?: string; token?: string | null } = {}) {
  if (token) tokenStore.set(token);
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider>{ui}</AuthProvider>
    </MemoryRouter>,
  );
}

export const page = <T,>(items: T[], total = items.length) => ({ items, total, offset: 0, limit: 20 });
