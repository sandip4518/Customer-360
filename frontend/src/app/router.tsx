import { createBrowserRouter, Navigate } from 'react-router-dom';
import { AppShell } from '../components/layout/AppShell';
import { ProtectedRoute } from '../components/layout/ProtectedRoute';
import { PERMISSIONS } from '../lib/permissions/permissions';
import { LoginPage } from '../features/auth/LoginPage';
import { RegisterPage } from '../features/auth/RegisterPage';
import { OverviewPage } from '../features/dashboard/OverviewPage';
import { CustomerDirectoryPage } from '../features/customers/CustomerDirectoryPage';
import { CustomerProfilePage } from '../features/customers/CustomerProfilePage';
import { IdentityReviewsPage } from '../features/identity-reviews/IdentityReviewsPage';
import { IdentityReviewDetailPage } from '../features/identity-reviews/IdentityReviewDetailPage';
import { MergeHistoryPage } from '../features/customer-merges/MergeHistoryPage';
import { DataIntegrationPage } from '../features/data-integration/DataIntegrationPage';
import { OrganizationPage } from '../features/organizations/OrganizationPage';

export const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  { path: '/register', element: <RegisterPage /> },
  {
    path: '/',
    element: (
      <ProtectedRoute>
        <AppShell />
      </ProtectedRoute>
    ),
    children: [
      { index: true, element: <OverviewPage /> },
      {
        path: 'customers',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.CUSTOMERS_READ}>
            <CustomerDirectoryPage />
          </ProtectedRoute>
        ),
      },
      {
        path: 'customers/:customerId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.CUSTOMERS_READ}>
            <CustomerProfilePage />
          </ProtectedRoute>
        ),
      },
      {
        path: 'identity-reviews',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.IDENTITY_REVIEWS_READ}>
            <IdentityReviewsPage />
          </ProtectedRoute>
        ),
      },
      {
        path: 'identity-reviews/:reviewId',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.IDENTITY_REVIEWS_READ}>
            <IdentityReviewDetailPage />
          </ProtectedRoute>
        ),
      },
      {
        path: 'merge-history',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.CUSTOMERS_READ}>
            <MergeHistoryPage />
          </ProtectedRoute>
        ),
      },
      {
        path: 'data-integration',
        element: (
          <ProtectedRoute
            requiredAnyPermission={[PERMISSIONS.SOURCE_SYSTEMS_READ, PERMISSIONS.INGESTION_READ]}
          >
            <DataIntegrationPage />
          </ProtectedRoute>
        ),
      },
      {
        path: 'organization',
        element: (
          <ProtectedRoute requiredPermission={PERMISSIONS.ORG_READ}>
            <OrganizationPage />
          </ProtectedRoute>
        ),
      },
    ],
  },
  { path: '*', element: <Navigate to="/" replace /> },
]);
