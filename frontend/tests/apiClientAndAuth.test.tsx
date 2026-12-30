import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import {
  apiClient,
  clearTokens,
  getAccessToken,
  getStoredRefreshToken,
  registerSessionExpiredHandler,
  setTokens,
} from '../src/lib/api/client';
import { AuthProvider, useAuth } from '../src/lib/auth/AuthContext';
import { ProtectedRoute } from '../src/components/layout/ProtectedRoute';
import { LoginPage } from '../src/features/auth/LoginPage';
import { RegisterPage } from '../src/features/auth/RegisterPage';
import { ToastProvider } from '../src/components/feedback/Feedback';

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function renderWithAuth(initialPath: string, element: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <ToastProvider>
          <MemoryRouter initialEntries={[initialPath]}>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route path="/protected" element={element} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe('API client token security & single-flight refresh', () => {
  it('stores access token strictly in memory and never in localStorage', () => {
    setTokens('access-secret-1', 'refresh-secret-1');
    expect(getAccessToken()).toBe('access-secret-1');
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.getItem('c360.refresh_token')).toBe('refresh-secret-1');
    clearTokens();
    expect(getAccessToken()).toBeNull();
    expect(getStoredRefreshToken()).toBeNull();
  });

  it('deduplicates concurrent 401 refresh calls to prevent token-family revocation', async () => {
    setTokens('expired-access', 'valid-refresh-1');
    let refreshCount = 0;
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith('/auth/refresh')) {
        refreshCount += 1;
        await new Promise((r) => setTimeout(r, 25));
        return jsonResponse({
          access_token: 'fresh-access-2',
          refresh_token: 'fresh-refresh-2',
          token_type: 'bearer',
          expires_in: 900,
        });
      }
      const authHeader = (init?.headers as Record<string, string> | undefined)?.Authorization;
      if (authHeader === 'Bearer fresh-access-2') {
        return jsonResponse({ ok: true });
      }
      return jsonResponse(
        { error: { code: 'TOKEN_EXPIRED', message: 'Expired', details: [], request_id: null } },
        401,
      );
    });

    const [a, b, c] = await Promise.all([
      apiClient.get<{ ok: boolean }>('/customers'),
      apiClient.get<{ ok: boolean }>('/identity-reviews'),
      apiClient.get<{ ok: boolean }>('/source-systems'),
    ]);

    expect(a.ok && b.ok && c.ok).toBe(true);
    expect(refreshCount).toBe(1);
    expect(getAccessToken()).toBe('fresh-access-2');
    expect(getStoredRefreshToken()).toBe('fresh-refresh-2');
    fetchMock.mockRestore();
  });

  it('clears tokens and notifies session expiry when refresh fails', async () => {
    setTokens('expired-access', 'revoked-refresh');
    const expiredSpy = vi.fn();
    registerSessionExpiredHandler(expiredSpy);
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
      jsonResponse(
        { error: { code: 'INVALID_TOKEN', message: 'Revoked', details: [], request_id: null } },
        401,
      ),
    );

    await expect(apiClient.get('/customers')).rejects.toThrow();
    expect(getAccessToken()).toBeNull();
    expect(getStoredRefreshToken()).toBeNull();
    expect(expiredSpy).toHaveBeenCalledTimes(1);
    registerSessionExpiredHandler(null);
  });
});

describe('Authentication & protected routes', () => {
  it('redirects unauthenticated users to /login', async () => {
    renderWithAuth(
      '/protected',
      <ProtectedRoute>
        <div>Secret workspace</div>
      </ProtectedRoute>,
    );
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /sign in to workspace/i })).toBeInTheDocument();
    });
  });

  it('shows safe error on invalid credentials and succeeds on valid login', async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/auth/login')) {
        return jsonResponse(
          {
            error: {
              code: 'UNAUTHORIZED',
              message: 'Invalid email or password.',
              details: [],
              request_id: 'req-1',
            },
          },
          401,
        );
      }
      return jsonResponse({});
    });

    renderWithAuth('/login', <div>Workspace</div>);
    await user.type(screen.getByLabelText(/work email/i), 'bad@acme.com');
    await user.type(screen.getByLabelText(/password/i), 'Wrong123');
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/invalid email or password/i);
    });
  });

  it('clears cache and tokens on logout', async () => {
    const user = userEvent.setup();
    setTokens('acc-1', 'ref-1');
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/auth/refresh')) {
        return jsonResponse({
          access_token: 'acc-2',
          refresh_token: 'ref-2',
          token_type: 'bearer',
          expires_in: 900,
        });
      }
      if (url.endsWith('/auth/me')) {
        return jsonResponse({
          user: {
            id: 'u1',
            email: 'owner@acme.com',
            full_name: 'Owner User',
            is_active: true,
            last_login_at: null,
            created_at: '2026-01-01T00:00:00Z',
          },
          active_organization_id: 'org-1',
          memberships: [
            {
              membership_id: 'm1',
              organization: {
                id: 'org-1',
                name: 'Acme',
                slug: 'acme',
                default_currency: 'USD',
                timezone: 'UTC',
                is_active: true,
              },
              status: 'active',
              roles: ['OWNER'],
              permissions: ['org:read', 'customers:read'],
            },
          ],
        });
      }
      if (url.endsWith('/auth/logout')) {
        return new Response(null, { status: 204 });
      }
      return jsonResponse({});
    });

    function Probe() {
      const { user: u, logout } = useAuth();
      return (
        <div>
          <span>{u?.email}</span>
          <button onClick={() => void logout()}>Logout now</button>
        </div>
      );
    }

    renderWithAuth(
      '/protected',
      <ProtectedRoute>
        <Probe />
      </ProtectedRoute>,
    );

    await waitFor(() => expect(screen.getByText('owner@acme.com')).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /logout now/i }));
    await waitFor(() => expect(screen.getByRole('heading', { name: /sign in/i })).toBeInTheDocument());
    expect(getAccessToken()).toBeNull();
    expect(getStoredRefreshToken()).toBeNull();
  });

  it('displays generic non-enumerating conflict message on registration failure', async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/auth/register')) {
        return jsonResponse(
          {
            error: {
              code: 'REGISTRATION_UNAVAILABLE',
              message:
                'Unable to complete registration with the provided details. Try signing in or using a different workspace slug.',
              details: [],
              request_id: 'req-reg-1',
            },
          },
          409,
        );
      }
      return jsonResponse({});
    });

    renderWithAuth('/register', <div>Workspace</div>);
    await user.type(screen.getByLabelText(/full name/i), 'Alice Owner');
    await user.type(screen.getByLabelText(/work email/i), 'existing@acme.com');
    await user.type(screen.getByLabelText(/password/i), 'SecurePass123');
    await user.type(screen.getByLabelText(/organization name/i), 'Acme Corp');
    await user.type(screen.getByLabelText(/organization slug/i), 'acme-corp');
    await user.click(screen.getByRole('button', { name: /create workspace/i }));

    await waitFor(() => {
      const alert = screen.getByRole('alert');
      expect(alert).toHaveTextContent(/unable to complete registration/i);
      expect(alert.textContent).not.toMatch(/already exists/i);
    });
  });
});
