import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { ShieldAlert } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import type { PermissionCode } from '../../lib/permissions/permissions';
import { Button } from '../ui/Button';

export function ProtectedRoute({
  children,
  requiredPermission,
  requiredAnyPermission,
}: {
  children: React.ReactNode;
  requiredPermission?: PermissionCode;
  requiredAnyPermission?: readonly PermissionCode[];
}) {
  const { isAuthenticated, isInitializing, can, canAny } = useAuth();
  const location = useLocation();

  if (isInitializing) {
    return (
      <div className="state-box" style={{ minHeight: '60vh', justifyContent: 'center' }}>
        <div className="skeleton" style={{ width: 180, height: 18 }} />
        <p className="muted text-sm">Verifying session…</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location.pathname + location.search }} replace />;
  }

  if (requiredPermission && !can(requiredPermission)) {
    return (
      <div className="card">
        <div className="state-box" role="alert">
          <ShieldAlert size={28} style={{ color: 'var(--color-danger)' }} aria-hidden="true" />
          <h2 className="state-title">Access restricted</h2>
          <p className="state-description">
            Your role in this organization does not include the{' '}
            <code>{requiredPermission}</code> permission required to view this page.
          </p>
          <Button variant="secondary" onClick={() => window.history.back()}>
            Go back
          </Button>
        </div>
      </div>
    );
  }

  if (requiredAnyPermission && !canAny(requiredAnyPermission)) {
    return (
      <div className="card">
        <div className="state-box" role="alert">
          <ShieldAlert size={28} style={{ color: 'var(--color-danger)' }} aria-hidden="true" />
          <h2 className="state-title">Access restricted</h2>
          <p className="state-description">
            Your role does not have permission to view this section.
          </p>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
