import React, { createContext, useCallback, useContext, useMemo, useState } from 'react';
import { AlertTriangle, Inbox, X } from 'lucide-react';
import { Button } from '../ui/Button';

export interface ToastItem {
  id: string;
  variant: 'success' | 'error' | 'info';
  message: string;
}

interface ToastContextValue {
  notify: (variant: ToastItem['variant'], message: string) => void;
  dismiss: (id: string) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const dismiss = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const notify = useCallback(
    (variant: ToastItem['variant'], message: string) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      setToasts((prev) => [...prev.slice(-3), { id, variant, message }]);
      window.setTimeout(() => dismiss(id), 5000);
    },
    [dismiss],
  );

  const value = useMemo(() => ({ notify, dismiss }), [notify, dismiss]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="toast-container" aria-live="polite" aria-atomic="true">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.variant}`} role="status">
            <span>{t.message}</span>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              aria-label="Dismiss notification"
              onClick={() => dismiss(t.id)}
              style={{ height: 22, padding: '0 4px' }}
            >
              <X size={14} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error('useToast must be used within ToastProvider.');
  return ctx;
}

export function SkeletonRows({ rows = 5 }: { rows?: number }) {
  return (
    <div className="stack-sm" style={{ padding: 20 }} aria-busy="true" aria-label="Loading data">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="skeleton" style={{ height: 24, width: `${100 - (i % 3) * 8}%` }} />
      ))}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="state-box">
      <Inbox size={28} className="muted" aria-hidden="true" />
      <h3 className="state-title">{title}</h3>
      <p className="state-description">{description}</p>
      {action}
    </div>
  );
}

export function ErrorState({
  title = 'Unable to load data',
  description,
  onRetry,
}: {
  title?: string;
  description: string;
  onRetry?: () => void;
}) {
  return (
    <div className="state-box" role="alert">
      <AlertTriangle size={28} style={{ color: 'var(--color-danger)' }} aria-hidden="true" />
      <h3 className="state-title">{title}</h3>
      <p className="state-description">{description}</p>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}
