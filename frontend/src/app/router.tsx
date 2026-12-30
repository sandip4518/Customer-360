import React from 'react';
import { createBrowserRouter, Navigate } from 'react-router-dom';
import { AppShell } from '../components/layout/AppShell';
import { ProtectedRoute } from '../components/layout/ProtectedRoute';
import { PERMISSIONS } from '../lib/permissions/permissions';
import { LazyRoute, RouteErrorElement } from './RouteFallbacks';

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
const MLIntelligencePage = React.lazy(() =>
  import('../features/ml/MLIntelligencePage').then((m) => ({
    default: m.MLIntelligencePage,
  })),
);
const MLModelDetailPage = React.lazy(() =>
  import('../features/ml/MLModelDetailPage').then((m) => ({
    default: m.MLModelDetailPage,
  })),
);

export const router = createBrowserRouter([
  {
    path: '/login',
    element: (
      <LazyRoute>
        <LoginPage />
      </LazyRoute>
    ),
    errorElement: <RouteErrorElement />,
  },
  {
    path: '/register',
    element: (
      <LazyRoute>
        <RegisterPage />
      </LazyRoute>
    ),
    errorElement: <RouteErrorElement />,
  },
  {
    path: '/',
    element: (
      <ProtectedRoute>
        <AppShell />
      </ProtectedRoute>
    ),
    errorElement: <RouteErrorElement />,
    children: [
      {
        index: true,
        element: (
          <LazyRoute>
            <OverviewPage />
          </LazyRoute>
        ),
      },
      {
        path: 'analytics',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.ANALYTICS_READ}>
            <LazyRoute>
              <AnalyticsPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'segments',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.SEGMENTS_READ}>
            <LazyRoute>
              <SegmentsPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'segments/:segmentId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.SEGMENTS_READ}>
            <LazyRoute>
              <SegmentDetailPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'interactions',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.INTERACTIONS_READ}>
            <LazyRoute>
              <InteractionsPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'interactions/:interactionId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.INTERACTIONS_READ}>
            <LazyRoute>
              <InteractionDetailPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'support-tickets',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.SUPPORT_TICKETS_READ}>
            <LazyRoute>
              <SupportTicketsPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'support-tickets/:ticketId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.SUPPORT_TICKETS_READ}>
            <LazyRoute>
              <SupportTicketDetailPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'campaigns',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.CAMPAIGNS_READ}>
            <LazyRoute>
              <CampaignsPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'campaigns/:campaignId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.CAMPAIGNS_READ}>
            <LazyRoute>
              <CampaignDetailPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'customers',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.CUSTOMERS_READ}>
            <LazyRoute>
              <CustomerDirectoryPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'customers/:customerId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.CUSTOMERS_READ}>
            <LazyRoute>
              <CustomerProfilePage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'identity-reviews',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.IDENTITY_REVIEWS_READ}>
            <LazyRoute>
              <IdentityReviewsPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'identity-reviews/:reviewId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.IDENTITY_REVIEWS_READ}>
            <LazyRoute>
              <IdentityReviewDetailPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'merge-history',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.CUSTOMERS_READ}>
            <LazyRoute>
              <MergeHistoryPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'data-integration',
        element: (
          <ProtectedRoute
            requiredAnyPermission={[PERMISSIONS.SOURCE_SYSTEMS_READ, PERMISSIONS.INGESTION_READ]}
          >
            <LazyRoute>
              <DataIntegrationPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'ml',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.ML_READ}>
            <LazyRoute>
              <MLIntelligencePage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'ml/models/:modelId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.ML_READ}>
            <LazyRoute>
              <MLModelDetailPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
      {
        path: 'organization',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.ORG_READ}>
            <LazyRoute>
              <OrganizationPage />
            </LazyRoute>
          </ProtectedRoute>
        ),
      },
    ],
  },
  { path: '*', element: <Navigate to="/" replace /> },
]);
