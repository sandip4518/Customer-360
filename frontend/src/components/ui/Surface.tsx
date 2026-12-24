import React from 'react';

export function Badge({
  variant = 'neutral',
  children,
}: {
  variant?: 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'info';
  children: React.ReactNode;
}) {
  return <span className={`badge badge-${variant}`}>{children}</span>;
}

export function Card({
  title,
  actions,
  children,
  className = '',
  noPadding = false,
}: {
  title?: React.ReactNode;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  noPadding?: boolean;
}) {
  return (
    <section className={`card ${className}`.trim()}>
      {(title || actions) && (
        <header className="card-header">
          {title && <h2 className="card-title">{title}</h2>}
          {actions && <div className="row">{actions}</div>}
        </header>
      )}
      <div className={noPadding ? '' : 'card-body'}>{children}</div>
    </section>
  );
}

export function Tabs({
  items,
  activeKey,
  onChange,
}: {
  items: Array<{ key: string; label: string; count?: number }>;
  activeKey: string;
  onChange: (key: string) => void;
}) {
  return (
    <div role="tablist" className="tabs-list">
      {items.map((item) => {
        const isActive = item.key === activeKey;
        return (
          <button
            key={item.key}
            role="tab"
            type="button"
            aria-selected={isActive}
            className={`tab-btn ${isActive ? 'active' : ''}`}
            onClick={() => onChange(item.key)}
          >
            {item.label}
            {typeof item.count === 'number' ? ` (${item.count})` : ''}
          </button>
        );
      })}
    </div>
  );
}
