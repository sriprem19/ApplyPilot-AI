import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import {
  apiClient,
  clearStoredToken,
  getStoredToken,
  setStoredToken,
} from "@/lib/api";
import type {
  AuthStatusResponse,
  TokenResponse,
  UserPublic,
} from "@/types/api";

interface AuthContextValue {
  user: UserPublic | null;
  loading: boolean;
  setupRequired: boolean;
  login: (email: string, password: string) => Promise<void>;
  setupAccount: (email: string, password: string, fullName: string) => Promise<void>;
  logout: () => void;
  refreshSession: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserPublic | null>(null);
  const [loading, setLoading] = useState(true);
  const [setupRequired, setSetupRequired] = useState(false);

  const refreshSession = useCallback(async () => {
    setLoading(true);
    try {
      const statusRes = await apiClient.get<AuthStatusResponse>("/auth/status");
      setSetupRequired(statusRes.data.setup_required);

      const token = getStoredToken();
      if (!token || statusRes.data.setup_required) {
        setUser(null);
        return;
      }

      const meRes = await apiClient.get<UserPublic>("/auth/me");
      setUser(meRes.data);
    } catch {
      clearStoredToken();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshSession();
  }, [refreshSession]);

  const login = async (email: string, password: string) => {
    const res = await apiClient.post<TokenResponse>("/auth/login", {
      email,
      password,
    });
    setStoredToken(res.data.access_token);
    setUser(res.data.user);
    setSetupRequired(false);
  };

  const setupAccount = async (email: string, password: string, fullName: string) => {
    const res = await apiClient.post<TokenResponse>("/auth/setup", {
      email,
      password,
      full_name: fullName,
    });
    setStoredToken(res.data.access_token);
    setUser(res.data.user);
    setSetupRequired(false);
  };

  const logout = () => {
    clearStoredToken();
    setUser(null);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        setupRequired,
        login,
        setupAccount,
        logout,
        refreshSession,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
