// Exact permission strings matching backend app/core/permissions.py.
export const PERMISSIONS = {
  ORG_READ: 'org:read',
  ORG_UPDATE: 'org:update',
  ORG_TRANSFER_OWNERSHIP: 'org:transfer_ownership',
  MEMBERS_READ: 'members:read',
  MEMBERS_INVITE: 'members:invite',
  MEMBERS_REMOVE: 'members:remove',
  MEMBERS_UPDATE_ROLE: 'members:update_role',
  ROLES_READ: 'roles:read',
  AUDIT_READ: 'audit:read',
  SOURCE_SYSTEMS_READ: 'source_systems:read',
  SOURCE_SYSTEMS_CREATE: 'source_systems:create',
  SOURCE_SYSTEMS_UPDATE: 'source_systems:update',
  SOURCE_SYSTEMS_DEACTIVATE: 'source_systems:deactivate',
  INGESTION_UPLOAD: 'ingestion:upload',
  INGESTION_READ: 'ingestion:read',
  INGESTION_RETRY: 'ingestion:retry',
  INGESTION_ERRORS_READ: 'ingestion:errors:read',
  INGESTION_CANCEL: 'ingestion:cancel',
  CUSTOMERS_READ: 'customers:read',
  CUSTOMERS_SEARCH: 'customers:search',
  CUSTOMERS_CREATE: 'customers:create',
  CUSTOMERS_UPDATE: 'customers:update',
  IDENTITY_REVIEWS_READ: 'identity_reviews:read',
  IDENTITY_REVIEWS_APPROVE: 'identity_reviews:approve',
  IDENTITY_REVIEWS_REJECT: 'identity_reviews:reject',
  CUSTOMERS_MERGE: 'customers:merge',
  CUSTOMERS_MERGE_REVERSE: 'customers:merge_reverse',
  ANALYTICS_READ: 'analytics:read',
  SUPPORT_READ: 'support:read',
  ML_READ: 'ml:read',
  ML_TRAIN: 'ml:train',
  ML_PREDICT: 'ml:predict',
  ML_MANAGE: 'ml:manage',
  SEGMENTS_READ: 'segments:read',
  SEGMENTS_CREATE: 'segments:create',
  SEGMENTS_UPDATE: 'segments:update',
  SEGMENTS_REFRESH: 'segments:refresh',
  SEGMENTS_MANAGE: 'segments:manage',
  SEGMENTS_MEMBERS_READ: 'segments:members:read',
  SEGMENTS_MEMBERS_MANAGE: 'segments:members:manage',
  INTERACTIONS_READ: 'interactions:read',
  INTERACTIONS_CREATE: 'interactions:create',
  INTERACTIONS_UPDATE: 'interactions:update',
  INTERACTIONS_MANAGE: 'interactions:manage',
  INTERACTIONS_READ_INTERNAL: 'interactions:read_internal',
  FOLLOWUPS_READ: 'followups:read',
  FOLLOWUPS_CREATE: 'followups:create',
  FOLLOWUPS_UPDATE: 'followups:update',
  FOLLOWUPS_MANAGE: 'followups:manage',
  FEEDBACK_READ: 'feedback:read',
  FEEDBACK_CREATE: 'feedback:create',
  FEEDBACK_MANAGE: 'feedback:manage',
  SUPPORT_TICKETS_READ: 'support_tickets:read',
  SUPPORT_TICKETS_CREATE: 'support_tickets:create',
  SUPPORT_TICKETS_UPDATE: 'support_tickets:update',
  SUPPORT_TICKETS_ASSIGN: 'support_tickets:assign',
  SUPPORT_TICKETS_RESOLVE: 'support_tickets:resolve',
  SUPPORT_TICKETS_CLOSE: 'support_tickets:close',
  SUPPORT_TICKETS_READ_EVENTS: 'support_tickets:read_events',
  SUPPORT_TICKETS_IMPORT: 'support_tickets:import',
} as const;

export type PermissionCode = (typeof PERMISSIONS)[keyof typeof PERMISSIONS];

export function hasPermission(
  permissions: readonly string[],
  required: PermissionCode,
): boolean {
  return permissions.includes(required);
}

export function hasAnyPermission(
  permissions: readonly string[],
  required: readonly PermissionCode[],
): boolean {
  return required.some((perm) => permissions.includes(perm));
}
