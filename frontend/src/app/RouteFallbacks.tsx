import React, { Suspense } from 'react';
import { isRouteErrorResponse, Link, useRouteError } from 'react-router-dom';
import { AlertTriangle } from 'lucide-react';
import { SkeletonRows } from '../components/feedback/Feedback';
import { Button } from '../components/ui/Button';

export function RouteFallback() {
  return (
    <div className="card" style={{ margin: '16px auto', maxWidth: 1200 }}>
      <SkeletonRows rows={5} />
    </div>
  );
}

export function LazyRoute({ children }: { children: React.ReactNode }) {
  return <Suspense fallback={<RouteFallback />}>{children}</Suspense>;
}

export function RouteErrorElement() {
  const error = useRouteError();
  let title = 'Unable to load this page';
  let description =
    'An unexpected rendering or network error occurred. Reload the page or return to Overview.';

  if (isRouteErrorResponse(error)) {
    title = `Error ${error.status}`;
    if (error.status === 404) {
      description = 'The requested page could not be found.';
    } else if (typeof error.statusText === 'string' && error.statusText.trim()) {
      description = error.statusText;
    }
  }

  return (
    <div className="card" style={{ margin: '32px auto', maxWidth: 640 }}>
      <div className="state-box" role="alert">
        <AlertTriangle size={28} style={{ color: 'var(--color-danger)' }} aria-hidden="true" />
        <h1 className="state-title">{title}</h1>
        <p className="state-description">{description}</p>
        <div className="row" style={{ gap: 8, justifyContent: 'center' }}>
          <Button variant="secondary" onClick={() => window.location.reload()}>
            Reload page
          </Button>
          <Link to="/">
            <Button variant="primary">Go to Overview</Button>
          </Link>
        </div>
      </div>
    </div>
  );
}
