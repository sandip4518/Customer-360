import React, { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Plus, Search, Trash2 } from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { segmentsApi } from '../../lib/api/endpoints';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import type { SegmentLifecycleStatus, SegmentType } from '../../types/api';
import {
  badgeVariantForStatus,
  extractSafeErrorMessage,
  formatDateTime,
} from '../../lib/utils/format';
import { Badge, Card } from '../../components/ui/Surface';
import { Button } from '../../components/ui/Button';
import { Input, Select, Textarea } from '../../components/ui/Field';
import { Dialog } from '../../components/ui/Dialog';
import { Pagination } from '../../components/ui/Pagination';
import {
  EmptyState,
  ErrorState,
  SkeletonRows,
  useToast,
} from '../../components/feedback/Feedback';
import {
  buildRuleDefinition,
  createSegmentFormSchema,
  type CreateSegmentFormValues,
  MONETARY_FIELDS,
  operatorsForField,
  RULE_FIELDS,
  type RulePredicateDraft,
  SEGMENT_TYPE_LABELS,
  segmentTypeBadgeVariant,
} from './segmentsShared';

export function SegmentsPage() {
  const { activeOrganization, can } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const orgId = activeOrganization?.id ?? 'none';
  const typeParam = (searchParams.get('segment_type') ?? '') as '' | SegmentType;
  const statusParam = (searchParams.get('lifecycle_status') ?? '') as '' | SegmentLifecycleStatus;
  const includeHistorical = searchParams.get('include_historical') === 'true';
  const qParam = searchParams.get('q') ?? '';
  const page = Math.max(1, Number.parseInt(searchParams.get('page') ?? '1', 10) || 1);
  const pageSize = 20;

  const [draftQ, setDraftQ] = useState(qParam);
  const [createOpen, setCreateOpen] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [ruleLogic, setRuleLogic] = useState<'and' | 'or'>('and');
  const [predicates, setPredicates] = useState<RulePredicateDraft[]>([
    { field: 'lifecycle_status', operator: 'equals', value: 'active' },
  ]);

  const canCreate = can(PERMISSIONS.SEGMENTS_CREATE);

  const form = useForm<CreateSegmentFormValues>({
    resolver: zodResolver(createSegmentFormSchema),
    defaultValues: {
      segment_key: '',
      segment_type: 'rule',
      display_name: '',
      description: '',
      currency_code: activeOrganization?.default_currency ?? 'USD',
      lifecycle_status: 'active',
      model_id: '',
      cluster_id: '0',
      rfm_recency_max: '',
      rfm_frequency_min: '',
      rfm_monetary_min: '',
      rfm_r_score_min: '',
      rfm_f_score_min: '',
      rfm_m_score_min: '',
    },
  });
  const selectedType = form.watch('segment_type');

  const updateParam = (updates: Record<string, string | null>) => {
    const next = new URLSearchParams(searchParams);
    for (const [k, v] of Object.entries(updates)) {
      if (!v) next.delete(k);
      else next.set(k, v);
    }
    if (!('page' in updates)) next.set('page', '1');
    setSearchParams(next);
  };

  const segmentsQuery = useQuery({
    queryKey: ['segments', orgId, typeParam, statusParam, includeHistorical, qParam, page],
    queryFn: ({ signal }) =>
      segmentsApi.list(
        {
          segment_type: typeParam || undefined,
          lifecycle_status: statusParam || undefined,
          include_historical: includeHistorical,
          q: qParam || undefined,
          page,
          page_size: pageSize,
        },
        signal,
      ),
  });

  const createMutation = useMutation({
    mutationFn: async (values: CreateSegmentFormValues) => {
      const currency = values.currency_code?.trim().toUpperCase() || null;
      if (values.segment_type === 'ml_kmeans') {
        if (!values.model_id?.trim()) {
          throw new Error('Provide an eligible production K-Means model UUID.');
        }
        const clusterId = Number.parseInt(values.cluster_id ?? '0', 10);
        return segmentsApi.create({
          segment_key: values.segment_key,
          segment_type: 'ml_kmeans',
          display_name: values.display_name || null,
          description: values.description || null,
          currency_code: currency,
          model_id: values.model_id.trim(),
          cluster_id: Number.isNaN(clusterId) ? 0 : clusterId,
          lifecycle_status: values.lifecycle_status,
        });
      }
      if (values.segment_type === 'rfm') {
        if (!currency) {
          throw new Error('RFM segments require a 3-letter ISO 4217 currency code.');
        }
        const def: Record<string, unknown> = { version: '1.0', currency_code: currency };
        if (values.rfm_recency_max) def.recency_max = Number.parseInt(values.rfm_recency_max, 10);
        if (values.rfm_frequency_min) {
          def.frequency_min = Number.parseInt(values.rfm_frequency_min, 10);
        }
        if (values.rfm_monetary_min) def.monetary_min = values.rfm_monetary_min;
        if (values.rfm_r_score_min) def.r_score_min = Number.parseInt(values.rfm_r_score_min, 10);
        if (values.rfm_f_score_min) def.f_score_min = Number.parseInt(values.rfm_f_score_min, 10);
        if (values.rfm_m_score_min) def.m_score_min = Number.parseInt(values.rfm_m_score_min, 10);
        return segmentsApi.create({
          segment_key: values.segment_key,
          segment_type: 'rfm',
          display_name: values.display_name || null,
          description: values.description || null,
          currency_code: currency,
          definition: def,
          lifecycle_status: values.lifecycle_status,
        });
      }
      if (values.segment_type === 'rule') {
        const usesMoney = predicates.some((p) => MONETARY_FIELDS.has(p.field));
        if (usesMoney && !currency) {
          throw new Error('Monetary rule fields require a 3-letter ISO 4217 currency code.');
        }
        return segmentsApi.create({
          segment_key: values.segment_key,
          segment_type: 'rule',
          display_name: values.display_name || null,
          description: values.description || null,
          currency_code: currency,
          definition: buildRuleDefinition(ruleLogic, predicates, currency ?? undefined),
          lifecycle_status: values.lifecycle_status,
        });
      }
      return segmentsApi.create({
        segment_key: values.segment_key,
        segment_type: 'static',
        display_name: values.display_name || null,
        description: values.description || null,
        currency_code: currency,
        definition: { version: '1.0' },
        lifecycle_status: values.lifecycle_status,
      });
    },
    onSuccess: () => {
      notify('success', 'Segment created.');
      setCreateOpen(false);
      setCreateError(null);
      form.reset();
      void queryClient.invalidateQueries({ queryKey: ['segments', orgId] });
    },
    onError: (err) => setCreateError(extractSafeErrorMessage(err, 'Could not create segment.')),
  });

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    updateParam({ q: draftQ.trim() || null });
  };

  const addPredicate = () => {
    if (predicates.length >= 20) return;
    setPredicates((prev) => [...prev, { field: 'country_code', operator: 'equals', value: '' }]);
  };

  const updatePredicate = (idx: number, patch: Partial<RulePredicateDraft>) => {
    setPredicates((prev) =>
      prev.map((row, i) => {
        if (i !== idx) return row;
        const next = { ...row, ...patch };
        if (patch.field) {
          const ops = operatorsForField(patch.field);
          if (!ops.includes(next.operator)) next.operator = ops[0] ?? 'equals';
        }
        return next;
      }),
    );
  };

  const removePredicate = (idx: number) => {
    setPredicates((prev) => (prev.length <= 1 ? prev : prev.filter((_, i) => i !== idx)));
  };

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-title">Customer Segments</h1>
          <p className="page-subtitle">
            Unified ML, RFM, rule-based, and static customer segments with immutable snapshot
            history.
          </p>
        </div>
        <div className="page-actions">
          {canCreate && (
            <Button
              variant="primary"
              onClick={() => {
                setCreateError(null);
                setCreateOpen(true);
              }}
            >
              <Plus size={15} /> Create segment
            </Button>
          )}
        </div>
      </header>

      <Card>
        <form
          onSubmit={handleSearch}
          className="row"
          style={{ flexWrap: 'wrap', gap: 10, marginBottom: 16 }}
        >
          <div style={{ flex: '1 1 220px', minWidth: 180 }}>
            <Input
              aria-label="Search segments"
              placeholder="Search key, name, or description…"
              value={draftQ}
              onChange={(e) => setDraftQ(e.target.value)}
            />
          </div>
          <Select
            aria-label="Filter by segment type"
            value={typeParam}
            onChange={(e) => updateParam({ segment_type: e.target.value || null })}
          >
            <option value="">All types</option>
            <option value="ml_kmeans">ML K-Means</option>
            <option value="rfm">RFM Criteria</option>
            <option value="rule">Rule-Based</option>
            <option value="static">Static List</option>
          </Select>
          <Select
            aria-label="Filter by lifecycle status"
            value={statusParam}
            onChange={(e) => updateParam({ lifecycle_status: e.target.value || null })}
          >
            <option value="">All statuses</option>
            <option value="active">Active</option>
            <option value="draft">Draft</option>
            <option value="archived">Archived</option>
          </Select>
          <label className="row text-sm" style={{ gap: 6, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={includeHistorical}
              onChange={(e) =>
                updateParam({ include_historical: e.target.checked ? 'true' : null })
              }
            />
            Show historical snapshots
          </label>
          <Button type="submit" variant="secondary">
            <Search size={14} /> Search
          </Button>
        </form>

        {segmentsQuery.isLoading ? (
          <SkeletonRows rows={5} />
        ) : segmentsQuery.isError ? (
          <ErrorState
            title="Unable to load segments"
            description={extractSafeErrorMessage(segmentsQuery.error, 'Try again shortly.')}
            onRetry={() => void segmentsQuery.refetch()}
          />
        ) : !segmentsQuery.data || segmentsQuery.data.items.length === 0 ? (
          <EmptyState
            title="No segments found"
            description={
              canCreate
                ? 'Create a rule-based, RFM, static, or ML-backed segment to get started.'
                : 'No customer segments have been created for this workspace yet.'
            }
          />
        ) : (
          <>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Segment</th>
                    <th>Type</th>
                    <th>Status</th>
                    <th>Version</th>
                    <th>Currency</th>
                    <th>Members</th>
                    <th>Last Refreshed</th>
                  </tr>
                </thead>
                <tbody>
                  {segmentsQuery.data.items.map((seg) => (
                    <tr key={seg.id}>
                      <td>
                        <Link to={`/segments/${seg.id}`} className="font-medium">
                          {seg.display_name || seg.segment_key}
                        </Link>
                        <div className="text-xs muted mono">{seg.segment_key}</div>
                      </td>
                      <td>
                        <Badge variant={segmentTypeBadgeVariant(seg.segment_type)}>
                          {SEGMENT_TYPE_LABELS[seg.segment_type]}
                        </Badge>
                      </td>
                      <td>
                        <div className="row" style={{ gap: 6 }}>
                          <Badge variant={badgeVariantForStatus(seg.lifecycle_status)}>
                            {seg.lifecycle_status}
                          </Badge>
                          {!seg.is_current && <Badge variant="neutral">historical</Badge>}
                        </div>
                      </td>
                      <td className="mono">v{seg.snapshot_version}</td>
                      <td className="mono">{seg.currency_code ?? '—'}</td>
                      <td className="mono">{seg.member_count}</td>
                      <td className="muted">
                        {seg.last_refreshed_at ? formatDateTime(seg.last_refreshed_at) : 'Never'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              page={segmentsQuery.data.page}
              totalPages={segmentsQuery.data.total_pages}
              total={segmentsQuery.data.total}
              pageSize={pageSize}
              onPageChange={(nextPage) => updateParam({ page: String(nextPage) })}
            />
          </>
        )}
      </Card>

      <Dialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Create Customer Segment"
        footer={
          <>
            <Button variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              disabled={createMutation.isPending}
              onClick={() => void form.handleSubmit((v) => createMutation.mutate(v))()}
            >
              {createMutation.isPending ? 'Creating…' : 'Create segment'}
            </Button>
          </>
        }
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void form.handleSubmit((v) => createMutation.mutate(v))();
          }}
          style={{ display: 'flex', flexDirection: 'column', gap: 12 }}
        >
          {createError && <div className="alert alert-danger">{createError}</div>}

          <Input
            label="Segment Key"
            placeholder="e.g., high_value_usd"
            error={form.formState.errors.segment_key?.message}
            {...form.register('segment_key')}
          />

          <div className="grid-2" style={{ gap: 12 }}>
            <Select label="Segment Type" {...form.register('segment_type')}>
              <option value="rule">Rule-Based</option>
              <option value="rfm">RFM Criteria</option>
              <option value="static">Static List</option>
              <option value="ml_kmeans">ML K-Means</option>
            </Select>
            <Select label="Lifecycle Status" {...form.register('lifecycle_status')}>
              <option value="active">Active</option>
              <option value="draft">Draft</option>
            </Select>
          </div>

          <div className="grid-2" style={{ gap: 12 }}>
            <Input
              label="Display Name"
              placeholder="Optional friendly label"
              {...form.register('display_name')}
            />
            <Input
              label={
                selectedType === 'rfm' ? 'Currency Code (Required)' : 'Currency Code (Optional)'
              }
              placeholder="USD"
              maxLength={3}
              error={form.formState.errors.currency_code?.message}
              {...form.register('currency_code')}
            />
          </div>

          <Textarea
            label="Description"
            rows={2}
            placeholder="Explain this segment's business purpose…"
            {...form.register('description')}
          />

          {selectedType === 'ml_kmeans' && (
            <div className="grid-2" style={{ gap: 12 }}>
              <Input
                label="Production K-Means Model ID"
                placeholder="UUID from ML registry"
                {...form.register('model_id')}
              />
              <Input
                label="Neutral Cluster Index"
                type="number"
                min={0}
                max={99}
                {...form.register('cluster_id')}
              />
            </div>
          )}

          {selectedType === 'rfm' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <p className="text-xs muted">
                Define explicit numeric or 1–5 score bounds (no hardcoded labels applied).
              </p>
              <div className="grid-2" style={{ gap: 10 }}>
                <Input
                  label="Max Recency (days)"
                  type="number"
                  min={0}
                  {...form.register('rfm_recency_max')}
                />
                <Input
                  label="Min Frequency (orders)"
                  type="number"
                  min={1}
                  {...form.register('rfm_frequency_min')}
                />
                <Input
                  label="Min Monetary Spend"
                  placeholder="e.g., 250.00"
                  {...form.register('rfm_monetary_min')}
                />
                <Input
                  label="Min R Score (1-5)"
                  type="number"
                  min={1}
                  max={5}
                  {...form.register('rfm_r_score_min')}
                />
                <Input
                  label="Min F Score (1-5)"
                  type="number"
                  min={1}
                  max={5}
                  {...form.register('rfm_f_score_min')}
                />
                <Input
                  label="Min M Score (1-5)"
                  type="number"
                  min={1}
                  max={5}
                  {...form.register('rfm_m_score_min')}
                />
              </div>
            </div>
          )}

          {selectedType === 'rule' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
                <Select
                  label="Combine Conditions"
                  value={ruleLogic}
                  onChange={(e) => setRuleLogic(e.target.value as 'and' | 'or')}
                >
                  <option value="and">AND (all match)</option>
                  <option value="or">OR (any matches)</option>
                </Select>
                <Button type="button" variant="secondary" size="sm" onClick={addPredicate}>
                  <Plus size={13} /> Add condition
                </Button>
              </div>
              {predicates.map((pred, idx) => {
                const ops = operatorsForField(pred.field);
                const needsValue = pred.operator !== 'is_null' && pred.operator !== 'is_not_null';
                return (
                  <div
                    key={idx}
                    style={{
                      display: 'grid',
                      gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))',
                      gap: 8,
                      alignItems: 'end',
                    }}
                  >
                    <Select
                      aria-label={`Rule field ${idx + 1}`}
                      value={pred.field}
                      onChange={(e) => updatePredicate(idx, { field: e.target.value })}
                    >
                      {RULE_FIELDS.map((f) => (
                        <option key={f.name} value={f.name}>
                          {f.label}
                        </option>
                      ))}
                    </Select>
                    <Select
                      aria-label={`Rule operator ${idx + 1}`}
                      value={pred.operator}
                      onChange={(e) => updatePredicate(idx, { operator: e.target.value })}
                    >
                      {ops.map((op) => (
                        <option key={op} value={op}>
                          {op}
                        </option>
                      ))}
                    </Select>
                    {needsValue ? (
                      <Input
                        aria-label={`Rule value ${idx + 1}`}
                        placeholder={
                          pred.operator === 'between'
                            ? 'low, high'
                            : pred.operator === 'in' || pred.operator === 'not_in'
                              ? 'a, b'
                              : 'Value'
                        }
                        value={pred.value}
                        onChange={(e) => updatePredicate(idx, { value: e.target.value })}
                      />
                    ) : (
                      <span className="text-xs muted">No value</span>
                    )}
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      aria-label={`Remove condition ${idx + 1}`}
                      onClick={() => removePredicate(idx)}
                      disabled={predicates.length <= 1}
                    >
                      <Trash2 size={14} />
                    </Button>
                  </div>
                );
              })}
            </div>
          )}
        </form>
      </Dialog>
    </div>
  );
}
