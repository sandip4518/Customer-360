import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, Ban, Plus, RefreshCw, Upload } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { ingestionApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import type { DatasetType, IngestionBatchResponse, SourceSystemType } from '../../types/api';
import {
  badgeVariantForStatus,
  extractSafeErrorMessage,
  formatBytes,
  formatDateTime,
} from '../../lib/utils/format';
import { Badge, Card, Tabs } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Input, Select } from '../../components/ui/Field';
import { Dialog } from '../../components/ui/Dialog';
import { Pagination } from '../../components/ui/Pagination';
import {
  EmptyState,
  ErrorState,
  SkeletonRows,
  useToast,
} from '../../components/feedback/Feedback';

const MAX_CLIENT_FILE_BYTES = 10 * 1024 * 1024; // Matches backend default MAX_UPLOAD_SIZE_MB=10.

export function DataIntegrationPage() {
  const { activeOrganization, can } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const orgId = activeOrganization?.id ?? 'none';

  const [tab, setTab] = useState('batches');
  const [batchPage, setBatchPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState('');

  // Create source modal
  const [sourceOpen, setSourceOpen] = useState(false);
  const [srcKey, setSrcKey] = useState('');
  const [srcName, setSrcName] = useState('');
  const [srcType, setSrcType] = useState<SourceSystemType>('crm');
  const [srcError, setSrcError] = useState<string | null>(null);

  // Upload form
  const [uploadSourceId, setUploadSourceId] = useState('');
  const [uploadDataset, setUploadDataset] = useState<DatasetType>('customers');
  const [worksheetName, setWorksheetName] = useState('');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  // Batch inspection drawer/modal
  const [inspectBatch, setInspectBatch] = useState<IngestionBatchResponse | null>(null);

  const canReadSources = can(PERMISSIONS.SOURCE_SYSTEMS_READ);
  const canCreateSource = can(PERMISSIONS.SOURCE_SYSTEMS_CREATE);
  const canDeactivateSource = can(PERMISSIONS.SOURCE_SYSTEMS_DEACTIVATE);
  const canReadIngestion = can(PERMISSIONS.INGESTION_READ);
  const canUpload = can(PERMISSIONS.INGESTION_UPLOAD);
  const canRetry = can(PERMISSIONS.INGESTION_RETRY);
  const canCancel = can(PERMISSIONS.INGESTION_CANCEL);
  const canReadErrors = can(PERMISSIONS.INGESTION_ERRORS_READ);

  const sourcesQuery = useQuery({
    queryKey: ['source-systems', orgId],
    queryFn: ({ signal }) => ingestionApi.listSources(undefined, signal),
    enabled: canReadSources,
  });

  const batchesQuery = useQuery({
    queryKey: ['ingestion-batches', orgId, statusFilter, batchPage],
    queryFn: ({ signal }) =>
      ingestionApi.listBatches(
        { status: statusFilter || undefined, page: batchPage, page_size: 15 },
        signal,
      ),
    enabled: canReadIngestion,
  });

  const summaryQuery = useQuery({
    queryKey: ['batch-summary', orgId, inspectBatch?.id],
    queryFn: ({ signal }) => ingestionApi.getValidationSummary(inspectBatch!.id, signal),
    enabled: Boolean(inspectBatch),
  });

  const errorsQuery = useQuery({
    queryKey: ['batch-errors', orgId, inspectBatch?.id],
    queryFn: ({ signal }) => ingestionApi.getErrors(inspectBatch!.id, 1, 25, signal),
    enabled: Boolean(inspectBatch) && canReadErrors,
  });

  const createSourceMutation = useMutation({
    mutationFn: () =>
      ingestionApi.createSource({
        system_key: srcKey.trim().toLowerCase(),
        name: srcName.trim(),
        system_type: srcType,
      }),
    onSuccess: () => {
      notify('success', 'Source system registered.');
      setSourceOpen(false);
      setSrcKey('');
      setSrcName('');
      setSrcError(null);
      void queryClient.invalidateQueries({ queryKey: ['source-systems', orgId] });
    },
    onError: (err) => setSrcError(extractSafeErrorMessage(err, 'Unable to register source.')),
  });

  const deactivateMutation = useMutation({
    mutationFn: (id: string) => ingestionApi.deactivateSource(id),
    onSuccess: () => {
      notify('info', 'Source system deactivated.');
      void queryClient.invalidateQueries({ queryKey: ['source-systems', orgId] });
    },
    onError: (err) => notify('error', extractSafeErrorMessage(err, 'Deactivation failed.')),
  });

  const uploadMutation = useMutation({
    mutationFn: () => {
      const fd = new FormData();
      fd.append('file', selectedFile!);
      fd.append('source_system_id', uploadSourceId);
      fd.append('dataset_type', uploadDataset);
      if (worksheetName.trim()) fd.append('worksheet_name', worksheetName.trim());
      return ingestionApi.upload(fd);
    },
    onSuccess: (batch) => {
      notify(
        batch.is_duplicate_upload ? 'info' : 'success',
        batch.is_duplicate_upload
          ? 'Duplicate upload detected; returned existing batch.'
          : `Upload finished with status: ${batch.status}.`,
      );
      setSelectedFile(null);
      setWorksheetName('');
      setUploadError(null);
      void queryClient.invalidateQueries({ queryKey: ['ingestion-batches', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['customers', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['identity-reviews', orgId] });
      void queryClient.invalidateQueries({ queryKey: ['overview', orgId] });
    },
    onError: (err) => setUploadError(extractSafeErrorMessage(err, 'Upload failed.')),
  });

  const retryMutation = useMutation({
    mutationFn: (id: string) => ingestionApi.retry(id),
    onSuccess: (batch) => {
      notify('success', `Retry completed (${batch.status}).`);
      void queryClient.invalidateQueries({ queryKey: ['ingestion-batches', orgId] });
    },
    onError: (err) => notify('error', extractSafeErrorMessage(err, 'Retry failed.')),
  });

  const cancelMutation = useMutation({
    mutationFn: (id: string) => ingestionApi.cancel(id),
    onSuccess: () => {
      notify('info', 'Batch cancelled.');
      void queryClient.invalidateQueries({ queryKey: ['ingestion-batches', orgId] });
    },
    onError: (err) => notify('error', extractSafeErrorMessage(err, 'Cancel failed.')),
  });

  const handleUploadSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setUploadError(null);
    if (!uploadSourceId) {
      setUploadError('Select an active source system.');
      return;
    }
    if (!selectedFile) {
      setUploadError('Choose a .csv or .xlsx file to upload.');
      return;
    }
    const lower = selectedFile.name.toLowerCase();
    if (!lower.endsWith('.csv') && !lower.endsWith('.xlsx')) {
      setUploadError('Only .csv and .xlsx files are supported by the backend.');
      return;
    }
    if (selectedFile.size === 0) {
      setUploadError('Selected file is empty.');
      return;
    }
    if (selectedFile.size > MAX_CLIENT_FILE_BYTES) {
      setUploadError('File exceeds the 10 MB upload limit.');
      return;
    }
    uploadMutation.mutate();
  };

  const activeSources = (sourcesQuery.data ?? []).filter((s) => s.is_active);

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-title">Data Integration</h1>
          <p className="page-subtitle">
            Manage registered source systems, upload CSV/XLSX datasets, and inspect batch quality.
          </p>
        </div>
        {canCreateSource && (
          <Button variant="primary" onClick={() => setSourceOpen(true)}>
            <Plus size={15} /> Register source
          </Button>
        )}
      </header>

      <Tabs
        activeKey={tab}
        onChange={setTab}
        items={[
          { key: 'batches', label: 'Ingestion Batches', count: batchesQuery.data?.total },
          { key: 'sources', label: 'Source Systems', count: sourcesQuery.data?.length },
          ...(canUpload ? [{ key: 'upload', label: 'Upload Dataset' }] : []),
        ]}
      />

      {tab === 'batches' && (
        <Card noPadding>
          <div className="card-header">
            <Select
              aria-label="Filter batches by status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setBatchPage(1);
              }}
            >
              <option value="">All statuses</option>
              <option value="completed">Completed</option>
              <option value="completed_with_errors">Completed with errors</option>
              <option value="failed">Failed</option>
              <option value="processing">Processing</option>
              <option value="cancelled">Cancelled</option>
            </Select>
          </div>
          {!canReadIngestion ? (
            <EmptyState
              title="Access restricted"
              description="Your role lacks ingestion:read permission."
            />
          ) : batchesQuery.isLoading ? (
            <SkeletonRows rows={5} />
          ) : batchesQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(batchesQuery.error, 'Failed to load batches.')}
              onRetry={() => void batchesQuery.refetch()}
            />
          ) : !batchesQuery.data || batchesQuery.data.items.length === 0 ? (
            <EmptyState
              title="No ingestion batches"
              description="Upload a CSV or XLSX file to run the Phase 3 ETL pipeline."
            />
          ) : (
            <>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Dataset</th>
                      <th>Status</th>
                      <th>Loaded / Review / Dup / Fail</th>
                      <th>Uploaded</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {batchesQuery.data.items.map((b) => {
                      const canRetryRow =
                        canRetry &&
                        (b.status === 'failed' || b.status === 'completed_with_errors');
                      const canCancelRow =
                        canCancel &&
                        (b.status === 'pending' ||
                          b.status === 'validating' ||
                          b.status === 'processing');
                      return (
                        <tr key={b.id}>
                          <td>
                            <div className="font-medium">{b.original_filename}</div>
                            <div className="text-xs muted">{formatBytes(b.file_size_bytes)}</div>
                          </td>
                          <td>
                            <Badge variant="neutral">{b.dataset_type}</Badge>
                          </td>
                          <td>
                            <Badge variant={badgeVariantForStatus(b.status)}>
                              {b.status.replace(/_/g, ' ')}
                            </Badge>
                          </td>
                          <td className="mono text-xs">
                            {b.loaded_rows} / {b.review_required_rows ?? 0} / {b.duplicate_rows} /{' '}
                            {b.failed_rows}
                          </td>
                          <td className="muted text-xs">{formatDateTime(b.created_at)}</td>
                          <td>
                            <div className="row">
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => setInspectBatch(b)}
                              >
                                Details
                              </Button>
                              {canRetryRow && (
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  loading={retryMutation.isPending}
                                  onClick={() => retryMutation.mutate(b.id)}
                                >
                                  <RefreshCw size={12} /> Retry
                                </Button>
                              )}
                              {canCancelRow && (
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  loading={cancelMutation.isPending}
                                  onClick={() => cancelMutation.mutate(b.id)}
                                >
                                  <Ban size={12} /> Cancel
                                </Button>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <Pagination
                page={batchesQuery.data.page}
                totalPages={batchesQuery.data.total_pages}
                total={batchesQuery.data.total}
                pageSize={batchesQuery.data.page_size}
                onPageChange={setBatchPage}
              />
            </>
          )}
        </Card>
      )}

      {tab === 'sources' && (
        <Card title="Registered Source Systems" noPadding>
          {!canReadSources ? (
            <EmptyState
              title="Access restricted"
              description="Your role lacks source_systems:read permission."
            />
          ) : sourcesQuery.isLoading ? (
            <SkeletonRows rows={4} />
          ) : sourcesQuery.isError ? (
            <ErrorState
              description={extractSafeErrorMessage(
                sourcesQuery.error,
                'Failed to load source systems.',
              )}
              onRetry={() => void sourcesQuery.refetch()}
            />
          ) : !sourcesQuery.data || sourcesQuery.data.length === 0 ? (
            <EmptyState
              title="No source systems"
              description="Register your first CRM, e-commerce, or spreadsheet source system."
            />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>System Key</th>
                    <th>Type</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {sourcesQuery.data.map((s) => (
                    <tr key={s.id}>
                      <td className="font-medium">{s.name}</td>
                      <td className="mono">{s.system_key}</td>
                      <td>{s.system_type}</td>
                      <td>
                        <Badge variant={s.is_active ? 'success' : 'neutral'}>
                          {s.is_active ? 'active' : 'inactive'}
                        </Badge>
                      </td>
                      <td>
                        {canDeactivateSource && s.is_active ? (
                          <Button
                            size="sm"
                            variant="secondary"
                            loading={deactivateMutation.isPending}
                            onClick={() => deactivateMutation.mutate(s.id)}
                          >
                            Deactivate
                          </Button>
                        ) : (
                          <span className="muted text-xs">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {tab === 'upload' && canUpload && (
        <Card title="Upload CSV or XLSX Dataset">
          <form onSubmit={handleUploadSubmit} className="stack" style={{ maxWidth: 560 }}>
            {uploadError && (
              <div className="alert alert-danger" role="alert">
                <AlertCircle size={16} /> <span>{uploadError}</span>
              </div>
            )}
            <Select
              label="Source system"
              value={uploadSourceId}
              onChange={(e) => setUploadSourceId(e.target.value)}
            >
              <option value="">Select active source system…</option>
              {activeSources.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} ({s.system_key})
                </option>
              ))}
            </Select>
            <Select
              label="Dataset type"
              value={uploadDataset}
              onChange={(e) => setUploadDataset(e.target.value as DatasetType)}
            >
              <option value="customers">customers (runs identity resolution)</option>
              <option value="orders">orders</option>
              <option value="order_items">order_items</option>
              <option value="transactions">transactions</option>
              <option value="support_tickets">support_tickets</option>
              <option value="interactions">interactions</option>
              <option value="campaign_events">campaign_events</option>
            </Select>
            <Input
              label="Worksheet name (optional, XLSX multi-sheet)"
              placeholder="customers_mixed"
              value={worksheetName}
              onChange={(e) => setWorksheetName(e.target.value)}
            />
            <div className="field">
              <label htmlFor="upload-file" className="field-label">
                Dataset file (.csv or .xlsx, max 10 MB)
              </label>
              <input
                id="upload-file"
                type="file"
                accept=".csv,.xlsx"
                className="input"
                style={{ paddingTop: 6 }}
                onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
              />
              {selectedFile && (
                <span className="field-hint">
                  Selected: {selectedFile.name} ({formatBytes(selectedFile.size)})
                </span>
              )}
            </div>
            <div>
              <Button type="submit" variant="primary" loading={uploadMutation.isPending}>
                <Upload size={14} /> Upload &amp; process
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Register Source Dialog */}
      <Dialog
        open={sourceOpen}
        title="Register source system"
        onClose={() => setSourceOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setSourceOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              loading={createSourceMutation.isPending}
              disabled={!srcKey.trim() || !srcName.trim()}
              onClick={() => createSourceMutation.mutate()}
            >
              Register
            </Button>
          </>
        }
      >
        <div className="stack">
          {srcError && (
            <div className="alert alert-danger" role="alert">
              {srcError}
            </div>
          )}
          <Input
            label="System key"
            placeholder="crm_main"
            hint="Lowercase letters, digits, and single underscores."
            value={srcKey}
            onChange={(e) => setSrcKey(e.target.value)}
          />
          <Input
            label="Display name"
            placeholder="Salesforce CRM"
            value={srcName}
            onChange={(e) => setSrcName(e.target.value)}
          />
          <Select
            label="System type"
            value={srcType}
            onChange={(e) => setSrcType(e.target.value as SourceSystemType)}
          >
            <option value="crm">crm</option>
            <option value="ecommerce">ecommerce</option>
            <option value="pos">pos</option>
            <option value="support">support</option>
            <option value="spreadsheet">spreadsheet</option>
            <option value="billing">billing</option>
            <option value="other">other</option>
          </Select>
        </div>
      </Dialog>

      {/* Batch Detail Dialog */}
      <Dialog
        open={inspectBatch !== null}
        title={inspectBatch ? `Batch: ${inspectBatch.original_filename}` : 'Batch details'}
        onClose={() => setInspectBatch(null)}
        large
        footer={
          <Button variant="secondary" onClick={() => setInspectBatch(null)}>
            Close
          </Button>
        }
      >
        {inspectBatch && (
          <div className="stack">
            <div className="kv-grid">
              <div>
                <div className="kv-label">Status</div>
                <Badge variant={badgeVariantForStatus(inspectBatch.status)}>
                  {inspectBatch.status}
                </Badge>
              </div>
              <div>
                <div className="kv-label">Dataset</div>
                <div className="kv-value">{inspectBatch.dataset_type}</div>
              </div>
              <div>
                <div className="kv-label">Checksum (SHA-256)</div>
                <div className="kv-value mono text-xs">{inspectBatch.file_checksum_sha256}</div>
              </div>
              <div>
                <div className="kv-label">Row Breakdown</div>
                <div className="kv-value mono text-xs">
                  total={inspectBatch.total_rows} loaded={inspectBatch.loaded_rows} review=
                  {inspectBatch.review_required_rows ?? 0} dup={inspectBatch.duplicate_rows} failed=
                  {inspectBatch.failed_rows}
                </div>
              </div>
            </div>

            {summaryQuery.data && (
              <div>
                <div className="kv-label" style={{ marginBottom: 6 }}>
                  Validation &amp; Identity Summary
                </div>
                <pre
                  className="mono text-xs"
                  style={{
                    background: 'var(--color-bg-subtle)',
                    padding: 12,
                    borderRadius: 'var(--radius-md)',
                    overflowX: 'auto',
                    margin: 0,
                  }}
                >
                  {JSON.stringify(summaryQuery.data.quality_summary, null, 2)}
                </pre>
              </div>
            )}

            {canReadErrors && errorsQuery.data && errorsQuery.data.items.length > 0 && (
              <div>
                <div className="kv-label" style={{ marginBottom: 6 }}>
                  Row Errors / Duplicates ({errorsQuery.data.total})
                </div>
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Row</th>
                        <th>Status</th>
                        <th>Code</th>
                        <th>Message</th>
                      </tr>
                    </thead>
                    <tbody>
                      {errorsQuery.data.items.map((err) => (
                        <tr key={err.id}>
                          <td className="mono">{err.row_number}</td>
                          <td>
                            <Badge variant={badgeVariantForStatus(err.validation_status)}>
                              {err.validation_status}
                            </Badge>
                          </td>
                          <td className="mono text-xs">{err.error_code ?? '—'}</td>
                          <td className="text-xs">{err.error_message ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}
      </Dialog>
    </div>
  );
}
