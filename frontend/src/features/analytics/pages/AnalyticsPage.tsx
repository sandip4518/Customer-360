import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, RefreshCw } from 'lucide-react';
import { analyticsApi } from '../../../lib/api/endpoints';
import { useAuth } from '../../../lib/auth/AuthContext';
import { Badge, Card } from '../../../components/ui/Surface';
import { Button } from '../../../components/ui/Button';
import { Pagination } from '../../../components/ui/Pagination';
import { ErrorState, SkeletonRows } from '../../../components/feedback/Feedback';
import type { AvailabilityStatus, CurrencyMetricValue } from '../../../types/api';
import { RevenueTrendChart } from '../charts/RevenueTrendChart';
import { OrderVolumeChart } from '../charts/OrderVolumeChart';
import { CohortHeatmap } from '../charts/CohortHeatmap';
import { RfmSegmentChart } from '../charts/RfmSegmentChart';
import { formatCurrency, formatPercent } from '../utils/format';
import '../analytics.css';

function availabilityBadge(status: AvailabilityStatus) {
  if (status === 'available') return <Badge variant="success">available</Badge>;
  if (status === 'insufficient_data') return <Badge variant="warning">insufficient data</Badge>;
  return <Badge variant="neutral">unavailable</Badge>;
}

function toIsoStart(dateStr: string): string | undefined {
  if (!dateStr) return undefined;
  return `${dateStr}T00:00:00Z`;
}

function toIsoEnd(dateStr: string): string | undefined {
  if (!dateStr) return undefined;
  return `${dateStr}T23:59:59Z`;
}

function CurrencyMetricList({
  items,
  emptyLabel,
}: {
  items: CurrencyMetricValue[];
  emptyLabel: string;
}) {
  if (items.length === 0) {
    return <span className="text-sm muted">{emptyLabel}</span>;
  }
  return (
    <div className="analytics-kpi-stack">
      {items.map((item) => (
        <div key={item.currency_code} className="analytics-kpi-currency-row">
          <span className="text-xs muted mono">{item.currency_code}</span>
          <span className="analytics-kpi-value" style={{ fontSize: 19 }}>
            {item.availability === 'available'
              ? formatCurrency(item.value, item.currency_code)
              : 'Insufficient data'}
          </span>
        </div>
      ))}
    </div>
  );
}

export function AnalyticsPage() {
  const { activeOrganization } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const [rfmPage, setRfmPage] = useState(1);
  const [selectedSegment, setSelectedSegment] = useState('');

  const startDate = searchParams.get('start_date') ?? '';
  const endDate = searchParams.get('end_date') ?? '';
  const currencyFilter = searchParams.get('currency') ?? '';
  const granularityRaw = searchParams.get('granularity') ?? 'month';
  const granularity: 'day' | 'week' | 'month' =
    granularityRaw === 'day' || granularityRaw === 'week' ? granularityRaw : 'month';

  const updateParam = (key: string, value: string) => {
    const next = new URLSearchParams(searchParams);
    if (value) next.set(key, value);
    else next.delete(key);
    setSearchParams(next, { replace: true });
    if (key === 'currency' || key === 'start_date' || key === 'end_date') {
      setRfmPage(1);
      setSelectedSegment('');
    }
  };

  const apiParams = useMemo(
    () => ({
      start_at: toIsoStart(startDate),
      end_at: toIsoEnd(endDate),
      currency: currencyFilter || undefined,
      granularity,
    }),
    [startDate, endDate, currencyFilter, granularity],
  );

  const orgId = activeOrganization?.id ?? 'none';

  const overviewQuery = useQuery({
    queryKey: ['analytics', orgId, 'overview', apiParams],
    queryFn: ({ signal }) => analyticsApi.overview(apiParams, signal),
  });

  const revenueQuery = useQuery({
    queryKey: ['analytics', orgId, 'revenue', apiParams],
    queryFn: ({ signal }) => analyticsApi.revenue(apiParams, signal),
  });

  const retentionQuery = useQuery({
    queryKey: ['analytics', orgId, 'retention', apiParams],
    queryFn: ({ signal }) => analyticsApi.retention(apiParams, signal),
  });

  const rfmCurrency =
    currencyFilter ||
    overviewQuery.data?.default_currency ||
    activeOrganization?.default_currency ||
    'USD';

  const rfmSegmentsQuery = useQuery({
    queryKey: ['analytics', orgId, 'rfm-segments', apiParams, rfmCurrency],
    queryFn: ({ signal }) =>
      analyticsApi.rfmSegments({ ...apiParams, currency: rfmCurrency }, signal),
  });

  const rfmQuery = useQuery({
    queryKey: ['analytics', orgId, 'rfm', apiParams, rfmCurrency, selectedSegment, rfmPage],
    queryFn: ({ signal }) =>
      analyticsApi.rfm(
        {
          ...apiParams,
          currency: rfmCurrency,
          segment: selectedSegment || undefined,
          page: rfmPage,
          page_size: 10,
        },
        signal,
      ),
  });

  const isFetchingAny =
    overviewQuery.isFetching ||
    revenueQuery.isFetching ||
    retentionQuery.isFetching ||
    rfmSegmentsQuery.isFetching ||
    rfmQuery.isFetching;

  const handleRefresh = () => {
    void Promise.all([
      overviewQuery.refetch(),
      revenueQuery.refetch(),
      retentionQuery.refetch(),
      rfmSegmentsQuery.refetch(),
      rfmQuery.refetch(),
    ]);
  };

  const overview = overviewQuery.data;
  const availableCurrencies = Array.from(
    new Set([
      ...(overview?.available_currencies ?? []),
      ...(overview?.default_currency ? [overview.default_currency] : []),
    ]),
  ).sort();

  const activeChartCurrency =
    currencyFilter ||
    (revenueQuery.data?.currencies_present.includes(overview?.default_currency ?? 'USD')
      ? (overview?.default_currency ?? 'USD')
      : (revenueQuery.data?.currencies_present[0] ?? overview?.default_currency ?? 'USD'));

  const chartPoints = (revenueQuery.data?.series ?? []).filter(
    (pt) => pt.currency_code === activeChartCurrency,
  );

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1 className="page-title">Customer Analytics</h1>
          <p className="page-subtitle">
            Reconciled, currency-separated business intelligence for{' '}
            {activeOrganization?.name ?? 'your workspace'}. No predictive ML claims.
          </p>
        </div>
        <Button variant="secondary" onClick={handleRefresh} disabled={isFetchingAny}>
          <RefreshCw size={15} />
          <span>{isFetchingAny ? 'Refreshing…' : 'Refresh'}</span>
        </Button>
      </div>

      {/* Filters Bar */}
      <Card>
        <div className="analytics-filters">
          <div className="analytics-filter-field">
            <label htmlFor="analytics-start-date">Start Date (UTC)</label>
            <input
              id="analytics-start-date"
              type="date"
              className="input"
              value={startDate}
              onChange={(e) => updateParam('start_date', e.target.value)}
            />
          </div>
          <div className="analytics-filter-field">
            <label htmlFor="analytics-end-date">End Date (UTC)</label>
            <input
              id="analytics-end-date"
              type="date"
              className="input"
              value={endDate}
              onChange={(e) => updateParam('end_date', e.target.value)}
            />
          </div>
          <div className="analytics-filter-field">
            <label htmlFor="analytics-currency">Currency</label>
            <select
              id="analytics-currency"
              className="input"
              value={currencyFilter}
              onChange={(e) => updateParam('currency', e.target.value)}
            >
              <option value="">All currencies (grouped)</option>
              {availableCurrencies.map((code) => (
                <option key={code} value={code}>
                  {code}
                </option>
              ))}
            </select>
          </div>
          <div className="analytics-filter-field">
            <label htmlFor="analytics-granularity">Trend Granularity</label>
            <select
              id="analytics-granularity"
              className="input"
              value={granularity}
              onChange={(e) => updateParam('granularity', e.target.value)}
            >
              <option value="day">Daily</option>
              <option value="week">Weekly</option>
              <option value="month">Monthly</option>
            </select>
          </div>
          {(startDate || endDate || currencyFilter || granularity !== 'month') && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setSearchParams({}, { replace: true });
                setSelectedSegment('');
                setRfmPage(1);
              }}
            >
              Clear filters
            </Button>
          )}
        </div>
      </Card>

      {/* Overview Loading / Error */}
      {overviewQuery.isLoading ? (
        <Card>
          <SkeletonRows rows={4} />
        </Card>
      ) : overviewQuery.isError ? (
        <ErrorState
          description={
            overviewQuery.error instanceof Error
              ? overviewQuery.error.message
              : 'Failed to load analytics overview.'
          }
          onRetry={() => void overviewQuery.refetch()}
        />
      ) : (
        overview && (
          <>
            {/* Data-Quality Reconciliation Warnings */}
            {overview.warnings.length > 0 && (
              <div className="analytics-warning-banner" role="status">
                <div className="row" style={{ gap: 8, alignItems: 'center', fontWeight: 600 }}>
                  <AlertTriangle size={16} aria-hidden="true" />
                  <span>Data-Quality & Reconciliation Warnings</span>
                </div>
                <ul className="analytics-warning-list">
                  {overview.warnings.map((w) => (
                    <li key={w.code}>
                      <span className="mono">{w.code}</span> ({w.count}): {w.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* KPI Summary Cards */}
            <div className="analytics-kpi-grid">
              <div className="analytics-kpi-card">
                <div className="analytics-kpi-head">
                  <span className="text-sm muted font-medium">Total Customers</span>
                  {availabilityBadge(overview.customers.availability)}
                </div>
                <div className="analytics-kpi-value">{overview.customers.total_customers}</div>
                <div className="text-xs muted">
                  Active (90d): {overview.customers.active_customers} · Purchasing:{' '}
                  {overview.customers.purchasing_customers}
                </div>
              </div>

              <div className="analytics-kpi-card">
                <div className="analytics-kpi-head">
                  <span className="text-sm muted font-medium">Net Revenue</span>
                  {availabilityBadge(
                    overview.net_revenue_by_currency.some((c) => c.availability === 'available')
                      ? 'available'
                      : 'insufficient_data',
                  )}
                </div>
                <CurrencyMetricList
                  items={overview.net_revenue_by_currency}
                  emptyLabel="No succeeded transactions"
                />
                <div className="text-xs muted">Grouped by ISO currency (no FX)</div>
              </div>

              <div className="analytics-kpi-card">
                <div className="analytics-kpi-head">
                  <span className="text-sm muted font-medium">Average Order Value</span>
                  {availabilityBadge(
                    overview.aov_by_currency.some((c) => c.availability === 'available')
                      ? 'available'
                      : 'insufficient_data',
                  )}
                </div>
                <CurrencyMetricList
                  items={overview.aov_by_currency}
                  emptyLabel="Insufficient eligible orders"
                />
                <div className="text-xs muted">Net of linked refunds &amp; chargebacks</div>
              </div>

              <div className="analytics-kpi-card">
                <div className="analytics-kpi-head">
                  <span className="text-sm muted font-medium">Historical Realized CLV</span>
                  {availabilityBadge(
                    overview.clv_by_currency.some((c) => c.availability === 'available')
                      ? 'available'
                      : 'insufficient_data',
                  )}
                </div>
                <CurrencyMetricList
                  items={overview.clv_by_currency}
                  emptyLabel="Insufficient paying customers"
                />
                <div className="text-xs muted">Descriptive only (not predictive LTV)</div>
              </div>

              <div className="analytics-kpi-card">
                <div className="analytics-kpi-head">
                  <span className="text-sm muted font-medium">Repeat Purchase Rate</span>
                  {availabilityBadge(overview.repeat_purchase_rate.availability)}
                </div>
                <div className="analytics-kpi-value">
                  {overview.repeat_purchase_rate.availability === 'available'
                    ? formatPercent(overview.repeat_purchase_rate.repeat_purchase_rate_pct)
                    : '—'}
                </div>
                <div className="text-xs muted">
                  {overview.repeat_purchase_rate.repeat_customers} /{' '}
                  {overview.repeat_purchase_rate.purchasing_customers} buyers with ≥ 2 orders
                </div>
              </div>

              <div className="analytics-kpi-card">
                <div className="analytics-kpi-head">
                  <span className="text-sm muted font-medium">Descriptive Churn</span>
                  {availabilityBadge(overview.churn.availability)}
                </div>
                <div className="analytics-kpi-value">
                  {overview.churn.availability === 'available'
                    ? formatPercent(overview.churn.churn_rate_pct)
                    : '—'}
                </div>
                <div className="text-xs muted">
                  {overview.churn.churn_inactivity_days}d inactivity window (not predictive)
                </div>
              </div>
            </div>

            {/* Population & Churn Details */}
            <div className="analytics-two-col">
              <Card title="Canonical Customer Breakdown">
                <div className="analytics-submetrics">
                  <div className="analytics-submetric-box">
                    <div className="text-xs muted">New in window</div>
                    <div className="font-semibold">{overview.customers.new_customers}</div>
                  </div>
                  <div className="analytics-submetric-box">
                    <div className="text-xs muted">Active (commerce)</div>
                    <div className="font-semibold">{overview.customers.active_customers}</div>
                  </div>
                  <div className="analytics-submetric-box">
                    <div className="text-xs muted">Inactive</div>
                    <div className="font-semibold">{overview.customers.inactive_customers}</div>
                  </div>
                  <div className="analytics-submetric-box">
                    <div className="text-xs muted">Anonymized retained</div>
                    <div className="font-semibold">{overview.customers.anonymized_customers}</div>
                  </div>
                  <div className="analytics-submetric-box">
                    <div className="text-xs muted">Merged stubs excluded</div>
                    <div className="font-semibold">{overview.customers.merged_stubs_excluded}</div>
                  </div>
                  <div className="analytics-submetric-box">
                    <div className="text-xs muted">CX Activity</div>
                    <div>{availabilityBadge(overview.customers.cx_activity_status)}</div>
                  </div>
                </div>
                <p className="text-xs muted" style={{ marginTop: 10 }}>
                  {overview.customers.activity_definition}
                </p>
              </Card>

              <Card title="Descriptive Churn Breakdown">
                <div className="analytics-submetrics">
                  <div className="analytics-submetric-box">
                    <div className="text-xs muted">Eligible prior buyers</div>
                    <div className="font-semibold">{overview.churn.eligible_prior_buyers}</div>
                  </div>
                  <div className="analytics-submetric-box">
                    <div className="text-xs muted">Churned (inactive)</div>
                    <div className="font-semibold">{overview.churn.churned_customers}</div>
                  </div>
                  <div className="analytics-submetric-box">
                    <div className="text-xs muted">New buyers excluded</div>
                    <div className="font-semibold">{overview.churn.newly_acquired_excluded}</div>
                  </div>
                  <div className="analytics-submetric-box">
                    <div className="text-xs muted">No purchase history</div>
                    <div className="font-semibold">
                      {overview.churn.unknown_activity_customers}
                    </div>
                  </div>
                </div>
                <p className="text-xs muted" style={{ marginTop: 10 }}>
                  Operational inactivity definition only ({overview.churn.churn_inactivity_days}
                  -day threshold). Predictive churn modeling is scheduled for Phase 7.
                </p>
              </Card>
            </div>

            {/* Revenue & Order Trends */}
            <div className="analytics-two-col">
              <Card
                title={`Revenue Trend (${activeChartCurrency})`}
                actions={<Badge variant="neutral">{granularity}</Badge>}
              >
                {revenueQuery.isLoading ? (
                  <SkeletonRows rows={4} />
                ) : revenueQuery.isError ? (
                  <ErrorState
                    description="Failed to load revenue trends."
                    onRetry={() => void revenueQuery.refetch()}
                  />
                ) : (
                  <RevenueTrendChart
                    points={chartPoints}
                    currencyCode={activeChartCurrency}
                    granularity={granularity}
                  />
                )}
              </Card>

              <Card
                title={`Eligible Order Volume (${activeChartCurrency})`}
                actions={<Badge variant="neutral">net &gt; 0</Badge>}
              >
                {revenueQuery.isLoading ? (
                  <SkeletonRows rows={4} />
                ) : revenueQuery.isError ? (
                  <ErrorState
                    description="Failed to load order volume trends."
                    onRetry={() => void revenueQuery.refetch()}
                  />
                ) : (
                  <OrderVolumeChart
                    points={chartPoints}
                    currencyCode={activeChartCurrency}
                    granularity={granularity}
                  />
                )}
              </Card>
            </div>

            {/* Cohort Retention Matrix */}
            <Card
              title="Monthly Cohort Retention (UTC)"
              actions={availabilityBadge(retentionQuery.data?.availability ?? 'insufficient_data')}
            >
              {retentionQuery.isLoading ? (
                <SkeletonRows rows={3} />
              ) : retentionQuery.isError ? (
                <ErrorState
                  description="Failed to load cohort retention."
                  onRetry={() => void retentionQuery.refetch()}
                />
              ) : (
                <CohortHeatmap cohorts={retentionQuery.data?.cohorts ?? []} />
              )}
            </Card>

            {/* RFM Segmentation */}
            <Card
              title={`RFM Segmentation (${rfmCurrency})`}
              actions={
                <div className="row" style={{ gap: 8 }}>
                  {availabilityBadge(rfmSegmentsQuery.data?.availability ?? 'insufficient_data')}
                  {selectedSegment && (
                    <Button variant="ghost" size="sm" onClick={() => setSelectedSegment('')}>
                      Clear segment
                    </Button>
                  )}
                </div>
              }
            >
              <div className="analytics-two-col">
                <div>
                  {rfmSegmentsQuery.isLoading ? (
                    <SkeletonRows rows={4} />
                  ) : (
                    <RfmSegmentChart
                      segments={rfmSegmentsQuery.data?.segments ?? []}
                      currencyCode={rfmCurrency}
                      selectedSegment={selectedSegment}
                      onSelectSegment={(seg) => {
                        setSelectedSegment(seg);
                        setRfmPage(1);
                      }}
                    />
                  )}
                </div>

                <div className="table-scroll">
                  {rfmQuery.isLoading ? (
                    <SkeletonRows rows={4} />
                  ) : rfmQuery.data && rfmQuery.data.items.length > 0 ? (
                    <>
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Customer</th>
                            <th>RFM</th>
                            <th>Segment</th>
                            <th>Orders</th>
                            <th>Monetary</th>
                          </tr>
                        </thead>
                        <tbody>
                          {rfmQuery.data.items.map((item) => (
                            <tr key={item.customer_id}>
                              <td>
                                <Link
                                  to={`/customers/${item.customer_id}`}
                                  className="font-medium"
                                >
                                  {item.full_name || item.primary_email || item.customer_id}
                                </Link>
                              </td>
                              <td className="mono">{item.rfm_code}</td>
                              <td>
                                <Badge variant="accent">{item.segment}</Badge>
                              </td>
                              <td>{item.frequency}</td>
                              <td>{formatCurrency(item.monetary, item.currency_code)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      <div style={{ marginTop: 10 }}>
                        <Pagination
                          page={rfmQuery.data.page}
                          pageSize={rfmQuery.data.page_size}
                          totalPages={rfmQuery.data.total_pages}
                          total={rfmQuery.data.total_scored_customers}
                          onPageChange={setRfmPage}
                        />
                      </div>
                    </>
                  ) : (
                    <div className="analytics-empty">
                      No customers scored in {rfmCurrency}
                      {selectedSegment ? ` for ${selectedSegment}` : ''}.
                    </div>
                  )}
                </div>
              </div>
              <p className="text-xs muted" style={{ marginTop: 10 }}>
                Deterministic rule-based RFM scoring restricted strictly to {rfmCurrency}. Not ML
                clustering (Phase 7).
              </p>
            </Card>

            {/* Deferred Capabilities */}
            <Card title="Planned Capabilities Not Yet Available">
              <div className="analytics-submetrics">
                {overview.unavailable_capabilities.map((cap) => (
                  <div key={cap.key} className="analytics-submetric-box">
                    <div className="row" style={{ justifyContent: 'space-between', gap: 6 }}>
                      <span className="text-sm font-medium">{cap.label}</span>
                      {availabilityBadge(cap.availability)}
                    </div>
                    <p className="text-xs muted" style={{ marginTop: 6 }}>
                      {cap.reason}
                    </p>
                  </div>
                ))}
              </div>
            </Card>
          </>
        )
      )}
    </div>
  );
}
