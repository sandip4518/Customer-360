import type { ApiErrorDetail, ApiErrorEnvelope, TokenPairResponse } from '../../types/api';

const DEFAULT_BASE_URL = 'http://localhost:8000/api/v1';
const DEFAULT_TIMEOUT_MS = 20_000;
const REFRESH_TOKEN_STORAGE_KEY = 'c360.refresh_token';

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL as string | undefined;
  const trimmed = configured?.trim();
  return (trimmed || DEFAULT_BASE_URL).replace(/\/+$/, '');
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ApiErrorDetail[];
  readonly requestId: string | null;

  constructor(params: {
    status: number;
    code: string;
    message: string;
    details?: ApiErrorDetail[];
    requestId?: string | null;
  }) {
    super(params.message);
    this.name = 'ApiError';
    this.status = params.status;
    this.code = params.code;
    this.details = params.details ?? [];
    this.requestId = params.requestId ?? null;
  }
}

// Token storage policy:
// - access_token is kept strictly in JS memory (never localStorage, never URL, never logs).
// - refresh_token is kept in sessionStorage (cleared automatically on tab close & logout).
// Documented trade-off until backend migrates refresh tokens to HttpOnly Secure cookies.
let inMemoryAccessToken: string | null = null;
let refreshInFlight: Promise<string | null> | null = null;
let sessionEpoch = 0;
let onSessionExpiredCallback: (() => void) | null = null;

export function setTokens(accessToken: string | null, refreshToken: string | null): void {
  sessionEpoch += 1;
  inMemoryAccessToken = accessToken;
  try {
    if (refreshToken) {
      window.sessionStorage.setItem(REFRESH_TOKEN_STORAGE_KEY, refreshToken);
    } else {
      window.sessionStorage.removeItem(REFRESH_TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage access errors in restricted environments.
  }
}

export function getSessionEpoch(): number {
  return sessionEpoch;
}

export function getAccessToken(): string | null {
  return inMemoryAccessToken;
}

export function getStoredRefreshToken(): string | null {
  try {
    return window.sessionStorage.getItem(REFRESH_TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function clearTokens(): void {
  setTokens(null, null);
}

export function registerSessionExpiredHandler(cb: (() => void) | null): void {
  onSessionExpiredCallback = cb;
}

function buildUrl(path: string, query?: Record<string, string | number | boolean | undefined | null>): string {
  const cleanPath = path.startsWith('/') ? path : `/${path}`;
  const url = new URL(`${getApiBaseUrl()}${cleanPath}`);
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v !== undefined && v !== null && String(v) !== '') {
        url.searchParams.set(k, String(v));
      }
    }
  }
  return url.toString();
}

async function parseErrorResponse(res: Response): Promise<ApiError> {
  const contentType = res.headers.get('content-type') ?? '';
  if (contentType.includes('application/json')) {
    try {
      const body = (await res.json()) as Partial<ApiErrorEnvelope>;
      if (body && body.error && typeof body.error.message === 'string') {
        return new ApiError({
          status: res.status,
          code: body.error.code || 'API_ERROR',
          message: body.error.message,
          details: Array.isArray(body.error.details) ? body.error.details : [],
          requestId: body.error.request_id ?? null,
        });
      }
    } catch {
      // Fall through to generic status error.
    }
  }
  return new ApiError({
    status: res.status,
    code: res.status >= 500 ? 'SERVER_ERROR' : 'HTTP_ERROR',
    message:
      res.status >= 500
        ? 'The server encountered an unexpected error. Please try again.'
        : `Request failed with status ${res.status}.`,
  });
}

// Single-flight refresh mutex prevents concurrent 401 responses from triggering
// duplicate refresh calls (which would activate backend token-family reuse revocation).
export async function refreshAccessTokenSingleFlight(): Promise<string | null> {
  if (refreshInFlight) {
    return refreshInFlight;
  }
  const currentRefresh = getStoredRefreshToken();
  if (!currentRefresh) {
    return null;
  }

  const startedEpoch = sessionEpoch;
  refreshInFlight = (async () => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), DEFAULT_TIMEOUT_MS);
    try {
      const res = await fetch(buildUrl('/auth/refresh'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: currentRefresh }),
        signal: controller.signal,
      });
      // Discard stale refresh result if session changed (logout or org switch) while in flight.
      if (startedEpoch !== sessionEpoch) {
        return null;
      }
      if (!res.ok) {
        clearTokens();
        onSessionExpiredCallback?.();
        return null;
      }
      const data = (await res.json()) as TokenPairResponse;
      if (startedEpoch !== sessionEpoch) {
        return null;
      }
      setTokens(data.access_token, data.refresh_token);
      return data.access_token;
    } catch {
      return null;
    } finally {
      window.clearTimeout(timer);
      refreshInFlight = null;
    }
  })();

  return refreshInFlight;
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  query?: Record<string, string | number | boolean | undefined | null>;
  body?: unknown;
  formData?: FormData;
  signal?: AbortSignal;
  timeoutMs?: number;
  skipAuth?: boolean;
  skipRefreshRetry?: boolean;
  accessTokenOverride?: string | null;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    method = 'GET',
    query,
    body,
    formData,
    signal,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    skipAuth = false,
    skipRefreshRetry = false,
    accessTokenOverride,
  } = options;

  const execute = async (tokenOverride?: string | null): Promise<Response> => {
    const controller = new AbortController();
    const onAbort = () => controller.abort();
    signal?.addEventListener('abort', onAbort, { once: true });
    const timer = window.setTimeout(() => controller.abort(), timeoutMs);

    const headers: Record<string, string> = {};
    const effectiveOverride = tokenOverride !== undefined ? tokenOverride : accessTokenOverride;
    const token = effectiveOverride !== undefined ? effectiveOverride : inMemoryAccessToken;
    if (!skipAuth && token) {
      headers['Authorization'] = `Bearer ${token}`;
    }
    let fetchBody: BodyInit | undefined;
    if (formData) {
      fetchBody = formData;
    } else if (body !== undefined) {
      headers['Content-Type'] = 'application/json';
      fetchBody = JSON.stringify(body);
    }

    try {
      return await fetch(buildUrl(path, query), {
        method,
        headers,
        body: fetchBody,
        signal: controller.signal,
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        throw new ApiError({
          status: 0,
          code: signal?.aborted ? 'REQUEST_CANCELLED' : 'REQUEST_TIMEOUT',
          message: signal?.aborted
            ? 'Request was cancelled.'
            : 'Request timed out. Please check backend connectivity.',
        });
      }
      throw new ApiError({
        status: 0,
        code: 'NETWORK_ERROR',
        message: 'Unable to reach the Customer 360 API. Verify the backend server is running.',
      });
    } finally {
      window.clearTimeout(timer);
      signal?.removeEventListener('abort', onAbort);
    }
  };

  let res = await execute();

  if (
    res.status === 401 &&
    !skipAuth &&
    !skipRefreshRetry &&
    path !== '/auth/login' &&
    path !== '/auth/register' &&
    path !== '/auth/refresh'
  ) {
    const newAccess = await refreshAccessTokenSingleFlight();
    if (newAccess) {
      res = await execute(newAccess);
    }
  }

  if (!res.ok) {
    throw await parseErrorResponse(res);
  }

  if (res.status === 204) {
    return undefined as T;
  }

  return (await res.json()) as T;
}

export const apiClient = {
  get: <T>(path: string, query?: RequestOptions['query'], signal?: AbortSignal) =>
    apiRequest<T>(path, { method: 'GET', query, signal }),
  post: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    apiRequest<T>(path, { ...options, method: 'POST', body }),
  patch: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    apiRequest<T>(path, { ...options, method: 'PATCH', body }),
  delete: <T>(path: string, options?: Omit<RequestOptions, 'method'>) =>
    apiRequest<T>(path, { ...options, method: 'DELETE' }),
  upload: <T>(path: string, formData: FormData, timeoutMs = 60_000) =>
    apiRequest<T>(path, { method: 'POST', formData, timeoutMs }),
};
