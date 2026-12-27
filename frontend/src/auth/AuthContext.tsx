
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  api,
  setUnauthorizedHandler,
  tokenStore,
} from "../services/api";
import type {
  AuthUser,
  ChangePasswordInput,
} from "../types/api";

interface AuthValue {
  isAuthenticated: boolean;
  isLoading: boolean;
  user: AuthUser | null;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  changePassword: (body: ChangePasswordInput) => Promise<void>;
  hasPermission: (permission: AuthUser["permissions"][number]) => boolean;
}

const Ctx = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => tokenStore.get());
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const clearSession = useCallback(() => {
    tokenStore.clear();
    setToken(null);
    setUser(null);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const result = await api.auth.login(email.trim(), password);

    setToken(result.access_token);
    setUser(result.user);
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.auth.logout();
    } finally {
      clearSession();
    }
  }, [clearSession]);

  const changePassword = useCallback(
    async (body: ChangePasswordInput) => {
      const result = await api.auth.changePassword(body);

      setToken(result.access_token);
      setUser(result.user);
    },
    [],
  );

  const hasPermission = useCallback(
    (permission: AuthUser["permissions"][number]) =>
      user?.permissions.includes(permission) ?? false,
    [user],
  );

  useEffect(() => {
    let active = true;

    setUnauthorizedHandler(clearSession);

    const restoreSession = async () => {
      try {
        const result = await api.auth.refresh();

        if (active && result) {
          setToken(result.access_token);
          setUser(result.user);
        }
      } catch {
        if (active) {
          clearSession();
        }
      } finally {
        if (active) {
          setIsLoading(false);
        }
      }
    };

    void restoreSession();

    return () => {
      active = false;
      setUnauthorizedHandler(null);
    };
  }, [clearSession]);

  const value = useMemo(
    () => ({
      isAuthenticated: token !== null && user !== null,
      isLoading,
      user,
      login,
      logout,
      changePassword,
      hasPermission,
    }),
    [
      token,
      user,
      isLoading,
      login,
      logout,
      changePassword,
      hasPermission,
    ],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(Ctx);

  if (!value) {
    throw new Error("useAuth must be used inside <AuthProvider>");
  }

  return value;
}
