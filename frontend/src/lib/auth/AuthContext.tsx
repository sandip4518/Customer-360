import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { authApi } from '../api/endpoints';
import {
  clearTokens,
  getAccessToken,
  getStoredRefreshToken,
  refreshAccessTokenSingleFlight,
  registerSessionExpiredHandler,
  setTokens,
} from '../api/client';
import type {
  AuthResponse,
  MembershipSummary,
  OrganizationSummary,
  UserResponse,
} from '../../types/api';
import {
  hasAnyPermission,
  hasPermission,
  type PermissionCode,
} from '../permissions/permissions';

interface AuthState {
  user: UserResponse | null;
  activeOrganization: OrganizationSummary | null;
  memberships: MembershipSummary[];
  roles: string[];
  permissions: string[];
  isInitializing: boolean;
  isAuthenticated: boolean;
  sessionExpiredMessage: string | null;
}

interface AuthContextValue extends AuthState {
  login: (payload: {
    email: string;
    password: string;
    organization_slug?: string;
  }) => Promise<AuthResponse>;
  register: (payload: {
    email: string;
    full_name: string;
    password: string;
    organization_name: string;
    organization_slug: string;
    default_currency?: string;
    timezone?: string;
  }) => Promise<AuthResponse>;
  logout: () => Promise<void>;
  refreshProfile: () => Promise<void>;
  can: (permission: PermissionCode) => boolean;
  canAny: (permissions: readonly PermissionCode[]) => boolean;
  clearSessionExpiredMessage: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const EMPTY_STATE: Omit<AuthState, 'isInitializing' | 'sessionExpiredMessage'> = {
  user: null,
  activeOrganization: null,
  memberships: [],
  roles: [],
  permissions: [],
  isAuthenticated: false,
};

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const [state, setState] = useState<AuthState>({
    ...EMPTY_STATE,
    isInitializing: true,
    sessionExpiredMessage: null,
  });

  const applySessionFromMe = useCallback(async () => {
    const me = await authApi.me();
    const activeMembership =
      me.memberships.find((m) => m.organization.id === me.active_organization_id) ??
      me.memberships[0] ??
      null;
    setState({
      user: me.user,
      activeOrganization: activeMembership?.organization ?? null,
      memberships: me.memberships,
      roles: activeMembership?.roles ?? [],
      permissions: activeMembership?.permissions ?? [],
      isAuthenticated: true,
      isInitializing: false,
      sessionExpiredMessage: null,
    });
  }, []);

  const resetAuthAndCache = useCallback(
    (expiredMessage: string | null = null) => {
      clearTokens();
      void queryClient.cancelQueries();
      queryClient.clear();
      setState({
        ...EMPTY_STATE,
        isInitializing: false,
        sessionExpiredMessage: expiredMessage,
      });
    },
    [queryClient],
  );

  // Register global expiration callback for single-flight refresh failures.
  useEffect(() => {
    registerSessionExpiredHandler(() => {
      resetAuthAndCache('Your session has expired. Please sign in again.');
    });
    return () => registerSessionExpiredHandler(null);
  }, [resetAuthAndCache]);

  // Attempt silent session hydration on reload using sessionStorage refresh token.
  useEffect(() => {
    let active = true;
    const bootstrap = async () => {
      if (!getStoredRefreshToken()) {
        if (active) {
          setState((prev) => ({ ...prev, isInitializing: false }));
        }
        return;
      }
      const token = await refreshAccessTokenSingleFlight();
      if (!token) {
        if (active) {
          resetAuthAndCache(null);
        }
        return;
      }
      try {
        await applySessionFromMe();
      } catch {
        if (active) {
          resetAuthAndCache(null);
        }
      }
    };
    void bootstrap();
    return () => {
      active = false;
    };
  }, [applySessionFromMe, resetAuthAndCache]);

  const applyAuthResponse = useCallback(
    async (resp: AuthResponse) => {
      // Capture previous session tokens so org switching revokes the old refresh-token family.
      const prevAccess = getAccessToken();
      const prevRefresh = getStoredRefreshToken();

      // Abort all in-flight queries from the previous org BEFORE wiping cache and binding new session.
      await queryClient.cancelQueries();
      queryClient.clear();
      setTokens(resp.access_token, resp.refresh_token);

      if (prevAccess && prevRefresh && prevRefresh !== resp.refresh_token) {
        try {
          await authApi.logout(prevRefresh, prevAccess);
        } catch {
          // Best-effort revocation; new session is already bound and old JWT expires naturally.
        }
      }

      setState({
        user: resp.user,
        activeOrganization: resp.active_organization,
        memberships: resp.active_organization
          ? [
              {
                membership_id: '',
                organization: resp.active_organization,
                status: 'active',
                roles: resp.roles,
                permissions: resp.permissions,
              },
            ]
          : [],
        roles: resp.roles,
        permissions: resp.permissions,
        isAuthenticated: true,
        isInitializing: false,
        sessionExpiredMessage: null,
      });
      // Fetch full membership list so multi-org switchers have real data.
      try {
        const me = await authApi.me();
        setState((prev) => ({ ...prev, memberships: me.memberships }));
      } catch {
        // Non-fatal: active org, roles, and permissions are already populated.
      }
    },
    [queryClient],
  );

  const login = useCallback(
    async (payload: { email: string; password: string; organization_slug?: string }) => {
      const resp = await authApi.login(payload);
      await applyAuthResponse(resp);
      return resp;
    },
    [applyAuthResponse],
  );

  const register = useCallback(
    async (payload: {
      email: string;
      full_name: string;
      password: string;
      organization_name: string;
      organization_slug: string;
      default_currency?: string;
      timezone?: string;
    }) => {
      const resp = await authApi.register(payload);
      await applyAuthResponse(resp);
      return resp;
    },
    [applyAuthResponse],
  );

  const logout = useCallback(async () => {
    const refresh = getStoredRefreshToken();
    try {
      if (refresh) {
        await authApi.logout(refresh);
      }
    } catch {
      // Always clear local session state even if server logout call fails.
    } finally {
      resetAuthAndCache(null);
    }
  }, [resetAuthAndCache]);

  const refreshProfile = useCallback(async () => {
    await applySessionFromMe();
  }, [applySessionFromMe]);

  const can = useCallback(
    (permission: PermissionCode) => hasPermission(state.permissions, permission),
    [state.permissions],
  );

  const canAny = useCallback(
    (permissions: readonly PermissionCode[]) => hasAnyPermission(state.permissions, permissions),
    [state.permissions],
  );

  const clearSessionExpiredMessage = useCallback(() => {
    setState((prev) => ({ ...prev, sessionExpiredMessage: null }));
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      ...state,
      login,
      register,
      logout,
      refreshProfile,
      can,
      canAny,
      clearSessionExpiredMessage,
    }),
    [state, login, register, logout, refreshProfile, can, canAny, clearSessionExpiredMessage],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within AuthProvider.');
  }
  return ctx;
}
