import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowLeftRight } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { orgApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import { extractSafeErrorMessage, formatDateTime } from '../../lib/utils/format';
import { Badge, Card, Tabs } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Input } from '../../components/ui/Field';
import { Dialog } from '../../components/ui/Dialog';
import {
  EmptyState,
  ErrorState,
  SkeletonRows,
  useToast,
} from '../../components/feedback/Feedback';

export function OrganizationPage() {
  const { user, activeOrganization, memberships, roles, permissions, can, login } = useAuth();
  const { notify } = useToast();
  const orgId = activeOrganization?.id ?? '';
  const [tab, setTab] = useState('details');

  // Switch org modal (honest re-authentication because backend has no switch-org endpoint).
  const [switchSlug, setSwitchSlug] = useState<string | null>(null);
  const [switchPassword, setSwitchPassword] = useState('');
  const [switchError, setSwitchError] = useState<string | null>(null);
  const [switching, setSwitching] = useState(false);

  const orgQuery = useQuery({
    queryKey: ['organization', orgId],
    queryFn: ({ signal }) => orgApi.get(orgId, signal),
    enabled: Boolean(orgId) && can(PERMISSIONS.ORG_READ),
  });

  const membersQuery = useQuery({
    queryKey: ['organization-members', orgId],
    queryFn: ({ signal }) => orgApi.members(orgId, signal),
    enabled: Boolean(orgId) && tab === 'members' && can(PERMISSIONS.MEMBERS_READ),
  });

  const auditQuery = useQuery({
    queryKey: ['organization-audit', orgId],
    queryFn: ({ signal }) => orgApi.auditLogs(orgId, signal),
    enabled: Boolean(orgId) && tab === 'audit' && can(PERMISSIONS.AUDIT_READ),
  });

  const handleSwitchConfirm = async () => {
    if (!switchSlug || !user?.email) return;
    setSwitching(true);
    setSwitchError(null);
    try {
      await login({
        email: user.email,
        password: switchPassword,
        organization_slug: switchSlug,
      });
      notify('success', `Switched to organization '${switchSlug}'.`);
      setSwitchSlug(null);
      setSwitchPassword('');
    } catch (err) {
      setSwitchError(extractSafeErrorMessage(err, 'Invalid password.'));
    } finally {
      setSwitching(false);
    }
  };

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-title">{activeOrganization?.name ?? 'Organization'}</h1>
          <p className="page-subtitle">
            Tenant settings, role permissions, memberships, and append-only audit logs.
          </p>
        </div>
      </header>

      <Tabs
        activeKey={tab}
        onChange={setTab}
        items={[
          { key: 'details', label: 'Details & Permissions' },
          ...(can(PERMISSIONS.MEMBERS_READ) ? [{ key: 'members', label: 'Members' }] : []),
          ...(can(PERMISSIONS.AUDIT_READ) ? [{ key: 'audit', label: 'Audit Logs' }] : []),
        ]}
      />

      {tab === 'details' && (
        <div className="stack">
          <Card title="Active Organization">
            {orgQuery.isLoading ? (
              <SkeletonRows rows={3} />
            ) : orgQuery.isError ? (
              <ErrorState
                description={extractSafeErrorMessage(orgQuery.error, 'Unable to load organization.')}
              />
            ) : (
              <div className="kv-grid">
                <div>
                  <div className="kv-label">Name</div>
                  <div className="kv-value">{orgQuery.data?.name ?? activeOrganization?.name}</div>
                </div>
                <div>
                  <div className="kv-label">Slug</div>
                  <div className="kv-value mono">
                    {orgQuery.data?.slug ?? activeOrganization?.slug}
                  </div>
                </div>
                <div>
                  <div className="kv-label">Default currency</div>
                  <div className="kv-value mono">
                    {orgQuery.data?.default_currency ?? activeOrganization?.default_currency}
                  </div>
                </div>
                <div>
                  <div className="kv-label">Timezone</div>
                  <div className="kv-value">
                    {orgQuery.data?.timezone ?? activeOrganization?.timezone}
                  </div>
                </div>
                <div>
                  <div className="kv-label">Your roles</div>
                  <div className="row">
                    {roles.map((r) => (
                      <Badge key={r} variant="accent">
                        {r}
                      </Badge>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="kv-label">Effective permissions</div>
                  <div className="kv-value">{permissions.length} granted</div>
                </div>
              </div>
            )}
          </Card>

          <Card title="Your Organizations" noPadding>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Organization</th>
                    <th>Slug</th>
                    <th>Roles</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {memberships.map((m) => {
                    const isCurrent = m.organization.id === activeOrganization?.id;
                    return (
                      <tr key={m.organization.id}>
                        <td className="font-medium">{m.organization.name}</td>
                        <td className="mono">{m.organization.slug}</td>
                        <td>{m.roles.join(', ')}</td>
                        <td>
                          <Badge variant={isCurrent ? 'success' : 'neutral'}>
                            {isCurrent ? 'active session' : m.status}
                          </Badge>
                        </td>
                        <td>
                          {isCurrent ? (
                            <span className="muted text-xs">Current</span>
                          ) : (
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => {
                                setSwitchError(null);
                                setSwitchPassword('');
                                setSwitchSlug(m.organization.slug);
                              }}
                            >
                              <ArrowLeftRight size={13} /> Switch
                            </Button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}

      {tab === 'members' && (
        <Card title="Organization Members" noPadding>
          {membersQuery.isLoading ? (
            <SkeletonRows rows={4} />
          ) : membersQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(membersQuery.error, 'Unable to load members.')}
            />
          ) : !membersQuery.data || membersQuery.data.length === 0 ? (
            <EmptyState title="No members" description="No members found." />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Email</th>
                    <th>Roles</th>
                    <th>Status</th>
                    <th>Joined</th>
                  </tr>
                </thead>
                <tbody>
                  {membersQuery.data.map((m) => (
                    <tr key={m.membership_id}>
                      <td className="font-medium">{m.full_name}</td>
                      <td>{m.email}</td>
                      <td>{m.roles.join(', ')}</td>
                      <td>
                        <Badge variant={m.status === 'active' ? 'success' : 'neutral'}>
                          {m.status}
                        </Badge>
                      </td>
                      <td className="muted">{formatDateTime(m.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {tab === 'audit' && (
        <Card title="Append-Only Audit Logs" noPadding>
          {auditQuery.isLoading ? (
            <SkeletonRows rows={5} />
          ) : auditQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(auditQuery.error, 'Unable to load audit logs.')}
            />
          ) : !auditQuery.data || auditQuery.data.length === 0 ? (
            <EmptyState title="No audit events" description="No audit events recorded yet." />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Action</th>
                    <th>Resource</th>
                    <th>Metadata</th>
                    <th>Timestamp</th>
                  </tr>
                </thead>
                <tbody>
                  {auditQuery.data.map((entry) => (
                    <tr key={entry.id}>
                      <td className="mono text-xs">{entry.action}</td>
                      <td className="text-xs">{entry.resource_type}</td>
                      <td className="mono text-xs muted">
                        {JSON.stringify(entry.metadata_json).slice(0, 120)}
                      </td>
                      <td className="muted text-xs">{formatDateTime(entry.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      <Dialog
        open={switchSlug !== null}
        title="Switch organization"
        description={`Re-authenticate to issue a scoped token for '${switchSlug}'. All cached data from the current organization will be cleared.`}
        onClose={() => setSwitchSlug(null)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setSwitchSlug(null)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              loading={switching}
              disabled={!switchPassword}
              onClick={() => void handleSwitchConfirm()}
            >
              Confirm switch
            </Button>
          </>
        }
      >
        <div className="stack">
          {switchError && (
            <div className="alert alert-danger" role="alert">
              {switchError}
            </div>
          )}
          <Input
            label="Confirm password"
            type="password"
            value={switchPassword}
            onChange={(e) => setSwitchPassword(e.target.value)}
          />
        </div>
      </Dialog>
    </div>
  );
}
