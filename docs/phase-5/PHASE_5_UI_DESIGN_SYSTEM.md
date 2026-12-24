# Phase 5 UI Design System

**Design Goal:** Clean, restrained enterprise SaaS aesthetic with strong hierarchy, accessible controls, and zero visual clutter.

---

## 1. Design Tokens (`src/styles/tokens.css`)

| Category | Key Tokens |
|---|---|
| **Canvas / Surfaces** | `--color-bg-canvas: #f8fafc`, `--color-bg-surface: #ffffff`, `--color-bg-subtle: #f1f5f9`, `--color-bg-sidebar: #0f172a` |
| **Borders** | `--color-border: #e2e8f0`, `--color-border-strong: #cbd5e1` |
| **Text** | `--color-text-primary: #0f172a`, `--color-text-secondary: #475569`, `--color-text-muted: #64748b` |
| **Primary Accent** | `--color-accent: #3730a3` (indigo-800), hover `#312e81`, soft `#eef2ff` |
| **Semantic Status** | Emerald (success/verified), Amber (pending/unverified/warning), Rose (danger/failed/rejected), Sky (info) |
| **Typography** | Inter / system sans-serif UI + JetBrains Mono / system monospace for UUIDs, emails, external IDs, checksums |
| **Spacing & Radii** | 4px scale (`--space-1`..`--space-8`), crisp `4px`/`6px`/`8px` radii, subtle shadows |

---

## 2. Reusable Components

- `Button` (`primary`, `secondary`, `danger`, `ghost`; `sm`, `md`, `lg`; `loading` disables duplicate clicks)
- `Input`, `Select`, `Textarea` (associated `<label>`, `aria-invalid`, `role="alert"` inline errors)
- `Card`, `Badge`, `Tabs` (`role="tablist"` / `role="tab"` / `aria-selected`)
- `Dialog` (focus moves into panel on open only — never steals focus on keystroke — `Escape` closes, backdrop click closes, `aria-modal="true"`)
- `Pagination`, `SkeletonRows`, `EmptyState`, `ErrorState`, `ToastProvider` (`aria-live="polite"`)

---

## 3. Responsive Breakpoints

- **Desktop (`>= 1025px`):** Fixed `248px` sidebar, 4-column stat grid, full topbar search.
- **Laptop/Tablet (`769px–1024px`):** Fixed sidebar, 2-column stat grid, compact search.
- **Tablet/Mobile (`<= 768px`):** Slide-over navigation drawer with backdrop, single-column grids, horizontally scrollable data tables inside cards (zero page overflow).
- **Small Mobile (`<= 480px`):** Single-column stat cards, compact org pill, tightened card padding.
