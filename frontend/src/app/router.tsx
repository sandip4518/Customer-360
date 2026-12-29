import React, { Suspense } from 'react';
import { createBrowserRouter, Navigate } from 'react-router-dom';
import { AppShell } from '../components/layout/AppShell';
import { ProtectedRoute } from '../components/layout/ProtectedRoute';
import { SkeletonRows } from '../components/feedback/Feedback';
import { PERMISSIONS } from '../lib/permissions/permissions';

const LoginPage = React.lazy(() =>
  import('../features/auth/LoginPage').then((m) => ({ default: m.LoginPage })),
);
const RegisterPage = React.lazy(() =>
  import('../features/auth/RegisterPage').then((m) => ({ default: m.RegisterPage })),
);
const OverviewPage = React.lazy(() =>
  import('../features/dashboard/OverviewPage').then((m) => ({ default: m.OverviewPage })),
);
const AnalyticsPage = React.lazy(() =>
  import('../features/analytics/pages/AnalyticsPage').then((m) => ({ default: m.AnalyticsPage })),
);
const SegmentsPage = React.lazy(() =>
  import('../features/segments/SegmentsPage').then((m) => ({ default: m.SegmentsPage })),
);
const SegmentDetailPage = React.lazy(() =>
  import('../features/segments/SegmentDetailPage').then((m) => ({ default: m.SegmentDetailPage })),
);
const InteractionsPage = React.lazy(() =>
  import('../features/experience/InteractionsPage').then((m) => ({
    default: m.InteractionsPage,
  })),
);
const InteractionDetailPage = React.lazy(() =>
  import('../features/experience/InteractionDetailPage').then((m) => ({
    default: m.InteractionDetailPage,
  })),
);
const SupportTicketsPage = React.lazy(() =>
  import('../features/support-tickets/SupportTicketsPage').then((m) => ({
    default: m.SupportTicketsPage,
  })),
);
const SupportTicketDetailPage = React.lazy(() =>
  import('../features/support-tickets/SupportTicketDetailPage').then((m) => ({
    default: m.SupportTicketDetailPage,
  })),
);
const CampaignsPage = React.lazy(() =>
  import('../features/campaigns/CampaignsPage').then((m) => ({
    default: m.CampaignsPage,
  })),
);
const CampaignDetailPage = React.lazy(() =>
  import('../features/campaigns/CampaignDetailPage').then((m) => ({
    default: m.CampaignDetailPage,
  })),
);
const CustomerDirectoryPage = React.lazy(() =>
  import('../features/customers/CustomerDirectoryPage').then((m) => ({
    default: m.CustomerDirectoryPage,
  })),
);
const CustomerProfilePage = React.lazy(() =>
  import('../features/customers/CustomerProfilePage').then((m) => ({
    default: m.CustomerProfilePage,
  })),
);
const IdentityReviewsPage = React.lazy(() =>
  import('../features/identity-reviews/IdentityReviewsPage').then((m) => ({
    default: m.IdentityReviewsPage,
  })),
);
const IdentityReviewDetailPage = React.lazy(() =>
  import('../features/identity-reviews/IdentityReviewDetailPage').then((m) => ({
    default: m.IdentityReviewDetailPage,
  })),
);
const MergeHistoryPage = React.lazy(() =>
  import('../features/customer-merges/MergeHistoryPage').then((m) => ({
    default: m.MergeHistoryPage,
  })),
);
const DataIntegrationPage = React.lazy(() =>
  import('../features/data-integration/DataIntegrationPage').then((m) => ({
    default: m.DataIntegrationPage,
  })),
);
const OrganizationPage = React.lazy(() =>
  import('../features/organizations/OrganizationPage').then((m) => ({
    default: m.OrganizationPage,
  })),
);

function RouteFallback() {
  return (
    <div className="card" style={{ margin: '16px auto', maxWidth: 1200 }}>
      <SkeletonRows rows={5} />
    </div>
  );
}

function withSuspense(node: React.ReactNode) {
  return <Suspense fallback={<RouteFallback />}>{node}</Suspense>;
}

export const router = createBrowserRouter([
  { path: '/login', element: withSuspense(<LoginPage />) },
  { path: '/register', element: withSuspense(<RegisterPage />) },
  {
    path: '/',
    element: (
      <ProtectedRoute>
        <AppShell />
      </ProtectedRoute>
    ),
    children: [
      { index: true, element: withSuspense(<OverviewPage />) },
      {
        path: 'analytics',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.ANALYTICS_READ}>
            {withSuspense(<AnalyticsPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'segments',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.SEGMENTS_READ}>
            {withSuspense(<SegmentsPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'segments/:segmentId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.SEGMENTS_READ}>
            {withSuspense(<SegmentDetailPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'interactions',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.INTERACTIONS_READ}>
            {withSuspense(<InteractionsPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'interactions/:interactionId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.INTERACTIONS_READ}>
            {withSuspense(<InteractionDetailPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'support-tickets',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.SUPPORT_TICKETS_READ}>
            {withSuspense(<SupportTicketsPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'support-tickets/:ticketId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.SUPPORT_TICKETS_READ}>
            {withSuspense(<SupportTicketDetailPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'campaigns',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.CAMPAIGNS_READ}>
            {withSuspense(<CampaignsPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'campaigns/:campaignId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.CAMPAIGNS_READ}>
            {withSuspense(<CampaignDetailPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'customers',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.CUSTOMERS_READ}>
            {withSuspense(<CustomerDirectoryPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'customers/:customerId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.CUSTOMERS_READ}>
            {withSuspense(<CustomerProfilePage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'identity-reviews',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.IDENTITY_REVIEWS_READ}>
            {withSuspense(<IdentityReviewsPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'identity-reviews/:reviewId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.IDENTITY_REVIEWS_READ}>
            {withSuspense(<IdentityReviewDetailPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'merge-history',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.CUSTOMERS_READ}>
            {withSuspense(<MergeHistoryPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'data-integration',
        element: (
          <ProtectedRoute
            requiredAnyPermission={[PERMISSIONS.SOURCE_SYSTEMS_READ, PERMISSIONS.INGESTION_READ]}
          >
            {withSuspense(<DataIntegrationPage />)}
          </ProtectedRoute>
        ),
      },
      {
        path: 'organization',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.ORG_READ}>
            {withSuspense(<OrganizationPage />)}
          </ProtectedRoute>
        ),
      },
    ],
  },
  { path: '*', element: <Navigate to="/" replace /> },
]);
