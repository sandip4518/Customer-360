import React, { useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  BarChart3,
  BrainCircuit,
  Building2,
  Database,
  GitMerge,
  Layers,
  LayoutDashboard,
  LifeBuoy,
  LogOut,
  Megaphone,
  Menu,
  MessageSquare,
  Search,
  ShieldCheck,
  Users,
  X,
} from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { PERMISSIONS } from '../../lib/permissions/permissions';
import { Button } from '../ui/Button';

export function AppShell() {
  const { user, activeOrganization, roles, can, logout } = useAuth();
  const navigate = useNavigate();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [searchInput, setSearchInput] = useState('');

  const navItems = [
    {
      to: '/',
      label: 'Overview',
      icon: LayoutDashboard,
      visible: true,
      end: true,
    },
    {
      to: '/analytics',
      label: 'Analytics',
      icon: BarChart3,
      visible: can(PERMISSIONS.ANALYTICS_READ),
    },
    {
      to: '/ml',
      label: 'ML Intelligence',
      icon: BrainCircuit,
      visible: can(PERMISSIONS.ML_READ),
    },
    {
      to: '/segments',
      label: 'Segments',
      icon: Layers,
      visible: can(PERMISSIONS.SEGMENTS_READ),
    },
    {
      to: '/interactions',
      label: 'Interactions',
      icon: MessageSquare,
      visible: can(PERMISSIONS.INTERACTIONS_READ),
    },
    {
      to: '/support-tickets',
      label: 'Support Tickets',
      icon: LifeBuoy,
      visible: can(PERMISSIONS.SUPPORT_TICKETS_READ),
    },
    {
      to: '/campaigns',
      label: 'Campaigns',
      icon: Megaphone,
      visible: can(PERMISSIONS.CAMPAIGNS_READ),
    },
    {
      to: '/customers',
      label: 'Customers',
      icon: Users,
      visible: can(PERMISSIONS.CUSTOMERS_READ),
    },
    {
      to: '/identity-reviews',
      label: 'Identity Reviews',
      icon: ShieldCheck,
      visible: can(PERMISSIONS.IDENTITY_REVIEWS_READ),
    },
    {
      to: '/merge-history',
      label: 'Merge History',
      icon: GitMerge,
      visible: can(PERMISSIONS.CUSTOMERS_READ),
    },
    {
      to: '/data-integration',
      label: 'Data Integration',
      icon: Database,
      visible: can(PERMISSIONS.SOURCE_SYSTEMS_READ) || can(PERMISSIONS.INGESTION_READ),
    },
    {
      to: '/organization',
      label: 'Organization',
      icon: Building2,
      visible: can(PERMISSIONS.ORG_READ),
    },
  ].filter((item) => item.visible);

  const handleGlobalSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const q = searchInput.trim();
    if (!q) {
      navigate('/customers');
      return;
    }
    navigate(`/customers?q=${encodeURIComponent(q)}`);
  };

  const handleLogout = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  return (
    <div className="app-shell">
      {sidebarOpen && (
        <div
          className="sidebar-backdrop"
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`} aria-label="Main navigation">
        <div className="sidebar-brand">
          <span className="brand-mark" aria-hidden="true">
            <Layers size={16} />
          </span>
          <span>Customer 360</span>
          <button
            type="button"
            className="btn btn-ghost btn-sm mobile-menu-btn"
            style={{ marginLeft: 'auto', color: '#cbd5e1' }}
            aria-label="Close navigation menu"
            onClick={() => setSidebarOpen(false)}
          >
            <X size={18} />
          </button>
        </div>

        <nav className="sidebar-nav">
          <div className="sidebar-section-label">Workspace</div>
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={() => setSidebarOpen(false)}
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              >
                <Icon size={17} aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <div className="font-medium" style={{ color: '#e2e8f0' }}>
            {activeOrganization?.name ?? 'No organization'}
          </div>
          <div>{roles.length > 0 ? roles.join(', ') : 'Member'}</div>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <div className="topbar-left">
            <Button
              variant="ghost"
              size="sm"
              className="mobile-menu-btn"
              aria-label="Open navigation menu"
              onClick={() => setSidebarOpen(true)}
            >
              <Menu size={18} />
            </Button>
            <span className="org-pill" title={activeOrganization?.name ?? undefined}>
              <Building2 size={14} className="muted" aria-hidden="true" />
              <span>{activeOrganization?.name ?? 'Workspace'}</span>
            </span>
            {can(PERMISSIONS.CUSTOMERS_SEARCH) && (
              <form className="topbar-search" onSubmit={handleGlobalSearch} role="search">
                <Search size={14} className="topbar-search-icon" aria-hidden="true" />
                <input
                  type="search"
                  placeholder="Search customers…"
                  aria-label="Search customers"
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                />
              </form>
            )}
          </div>

          <div className="topbar-right">
            <div className="text-sm topbar-user-info">
              <div className="font-medium">{user?.full_name ?? 'Account'}</div>
              <div className="text-xs muted">{user?.email}</div>
            </div>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void handleLogout()}
              aria-label="Sign out"
            >
              <LogOut size={14} />
              <span>Sign out</span>
            </Button>
          </div>
        </header>

        <main className="page-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
