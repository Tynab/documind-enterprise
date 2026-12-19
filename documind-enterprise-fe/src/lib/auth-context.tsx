"use client";

import { useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";

import {
  ApiError,
  apiFetch,
  getErrorMessage,
  getToken,
  setToken,
  TOKEN_STORAGE_KEY,
  UNAUTHORIZED_EVENT,
} from "@/lib/api";
import { loginPathFor, safeNextPath } from "@/lib/navigation";
import type { User } from "@/lib/types";

type AuthContextValue = {
  user: User | null;
  loading: boolean;
  /** Set when the session could not be checked (server down), not when it is invalid. */
  connectionError: string;
  retry: () => void;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [connectionError, setConnectionError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    const hydrateSession = async () => {
      if (!getToken()) return;
      try {
        const profile = await apiFetch<User>("/auth/me");
        if (active) {
          setUser(profile);
          setConnectionError("");
        }
      } catch (caught) {
        // Only a rejected token ends the session; a restart or network blip
        // keeps it so the user can retry instead of signing in again.
        if (!(caught instanceof ApiError && caught.status === 401) && active) {
          setConnectionError(getErrorMessage(caught, "Không thể kết nối máy chủ."));
        }
      }
    };
    hydrateSession().finally(() => {
      if (active) setLoading(false);
    });
    return () => {
      active = false;
    };
  }, [attempt]);

  const retry = useCallback(() => {
    setLoading(true);
    setConnectionError("");
    setAttempt((value) => value + 1);
  }, []);

  useEffect(() => {
    const handleUnauthorized = () => {
      setUser(null);
      router.replace(loginPathFor(window.location.pathname, window.location.search));
    };
    // Another tab signed in or out: follow it so this tab never shows one
    // person's name over another person's data.
    const handleStorage = (event: StorageEvent) => {
      if (event.key !== TOKEN_STORAGE_KEY && event.key !== null) return;
      if (!getToken()) {
        handleUnauthorized();
        return;
      }
      apiFetch<User>("/auth/me")
        .then(setUser)
        .catch(() => undefined);
    };
    window.addEventListener(UNAUTHORIZED_EVENT, handleUnauthorized);
    window.addEventListener("storage", handleStorage);
    return () => {
      window.removeEventListener(UNAUTHORIZED_EVENT, handleUnauthorized);
      window.removeEventListener("storage", handleStorage);
    };
  }, [router]);

  const login = useCallback(async (email: string, password: string) => {
    const result = await apiFetch<{
      access_token: string;
      user: User;
    }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    setToken(result.access_token);
    setUser(result.user);
    setConnectionError("");
    router.replace(safeNextPath(window.location.search));
  }, [router]);

  const logout = useCallback(() => {
    // Forget the token at once, and revoke it on the server too (best effort).
    const token = getToken();
    setToken(null);
    if (token) {
      void apiFetch("/auth/logout", {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      }).catch(() => undefined);
    }
    setUser(null);
    router.replace("/login");
  }, [router]);

  const value = useMemo(
    () => ({ user, loading, connectionError, retry, login, logout }),
    [user, loading, connectionError, retry, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
