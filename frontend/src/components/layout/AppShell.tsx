import * as React from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import {
  Activity,
  BellRing,
  Building2,
  Database,
  FolderOpen,
  GitMerge,
  LayoutDashboard,
  LogOut,
  Map,
  Menu,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  ScrollText,
  Search,
  Settings2,
  Shield,
  SlidersHorizontal,
  Upload,
  Users,
  X,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useAuthStore } from '../../store/auth'
import { cn } from '../../lib/cn'
import { ThemeToggle } from './ThemeToggle'
import { LiveIndicator } from './LiveIndicator'
import { NotificationBell } from './NotificationBell'
import { CommandPalette } from './CommandPalette'
import { IdleGuard } from './IdleGuard'
import { useLiveStore } from '../../store/live'
import { useLiveEvents } from '../../hooks/useLiveEvents'

interface NavItem {
  to: string
  labelKey: string
  icon: typeof LayoutDashboard
  permission?: string | string[]
}

interface NavGroup {
  titleKey: string
  items: NavItem[]
}

const NAV_GROUPS: NavGroup[] = [
  {
    titleKey: 'nav.overview',
    items: [{ to: '/', labelKey: 'nav.dashboard', icon: LayoutDashboard }],
  },
  {
    titleKey: 'nav.registry',
    items: [
      { to: '/registry', labelKey: 'nav.people', icon: Database, permission: 'registry.read' },
      {
        to: '/registry/duplicates',
        labelKey: 'nav.duplicates',
        icon: GitMerge,
        permission: 'duplicates.review',
      },
    ],
  },
  {
    titleKey: 'nav.casework',
    items: [
      { to: '/cases', labelKey: 'nav.cases', icon: FolderOpen, permission: 'case.read' },
      { to: '/alerts', labelKey: 'nav.alerts', icon: BellRing, permission: 'alerts.view' },
      {
        to: '/access-requests',
        labelKey: 'nav.access_requests',
        icon: Shield,
        permission: ['access.request', 'access.approve'],
      },
    ],
  },
  {
    titleKey: 'nav.intelligence',
    items: [
      {
        to: '/trends',
        labelKey: 'nav.trends',
        icon: Map,
        permission: ['trends.view', 'hotspots.view'],
      },
      { to: '/assistant', labelKey: 'nav.assistant', icon: MessageSquare, permission: 'chat.use' },
    ],
  },
  {
    titleKey: 'nav.data',
    items: [
      {
        to: '/import',
        labelKey: 'nav.import',
        icon: Upload,
        permission: ['registry.import', 'admin.import'],
      },
    ],
  },
  {
    titleKey: 'nav.administration',
    items: [
      { to: '/admin/users', labelKey: 'nav.users', icon: Users, permission: 'admin.users' },
      { to: '/admin/org', labelKey: 'nav.org', icon: Building2, permission: 'admin.org' },
      { to: '/admin/config', labelKey: 'nav.config', icon: Settings2, permission: 'admin.config' },
      {
        to: '/admin/permissions',
        labelKey: 'nav.permissions',
        icon: SlidersHorizontal,
        permission: 'admin.permissions',
      },
      {
        to: '/admin/dashboards',
        labelKey: 'nav.dashboards',
        icon: LayoutDashboard,
        permission: 'admin.dashboards',
      },
      { to: '/admin/audit', labelKey: 'nav.audit', icon: ScrollText, permission: 'audit.view' },
      { to: '/admin/health', labelKey: 'nav.health', icon: Activity, permission: 'admin.health' },
    ],
  },
]

export function PageHeader({
  breadcrumb,
  title,
  subtitle,
  actions,
}: {
  breadcrumb?: string
  title: string
  subtitle?: string
  actions?: React.ReactNode
}) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        {breadcrumb && <p className="mb-1 text-2xs text-text-3">{breadcrumb}</p>}
        <h1 className="text-lg font-semibold text-text">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-text-2">{subtitle}</p>}
      </div>
      {actions && <div className="flex items-center gap-2 shrink-0">{actions}</div>}
    </div>
  )
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { t } = useTranslation()
  const location = useLocation()
  const navigate = useNavigate()
  const { user, permissions, settings, logout } = useAuthStore()
  const liveStatus = useLiveStore((s) => s.status)
  useLiveEvents()

  const [collapsed, setCollapsed] = React.useState(false)
  const [mobileOpen, setMobileOpen] = React.useState(false)
  const [paletteOpen, setPaletteOpen] = React.useState(false)

  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPaletteOpen(true)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const canSee = (perm?: string | string[]) => {
    if (!perm) return true
    if (Array.isArray(perm)) return perm.some((p) => permissions.includes(p))
    return permissions.includes(perm)
  }

  const handleLogout = async () => {
    await logout()
    navigate('/login')
  }

  const renderSidebarContent = () => (
    <nav aria-label="Primary navigation" className="flex h-full flex-col justify-between py-3">
      <div className="space-y-4 overflow-y-auto px-2">
        {NAV_GROUPS.map((group) => {
          const visibleItems = group.items.filter((i) => canSee(i.permission))
          if (visibleItems.length === 0) return null
          return (
            <div key={group.titleKey}>
              {!collapsed && (
                <p className="mb-1 px-2 text-2xs font-medium uppercase tracking-wider text-text-3">
                  {t(group.titleKey)}
                </p>
              )}
              <ul className="space-y-0.5">
                {visibleItems.map((item) => {
                  const Icon = item.icon
                  const active =
                    item.to === '/'
                      ? location.pathname === '/'
                      : location.pathname.startsWith(item.to)
                  return (
                    <li key={item.to}>
                      <Link
                        to={item.to}
                        onClick={() => setMobileOpen(false)}
                        title={collapsed ? t(item.labelKey) : undefined}
                        className={cn(
                          'flex items-center gap-2.5 rounded-sm px-2.5 py-2 text-sm font-medium transition-colors duration-150',
                          active
                            ? 'bg-accent-soft text-accent'
                            : 'text-text-2 hover:bg-surface-2 hover:text-text',
                        )}
                      >
                        <Icon className="h-5 w-5 shrink-0 stroke-[1.5]" aria-hidden="true" />
                        {!collapsed && <span className="truncate">{t(item.labelKey)}</span>}
                      </Link>
                    </li>
                  )
                })}
              </ul>
            </div>
          )
        })}
      </div>

      <div className="border-t border-border px-2 pt-2 hidden lg:block">
        <button
          type="button"
          onClick={() => setCollapsed((c) => !c)}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          className="flex w-full items-center gap-2 rounded-sm px-2.5 py-2 text-xs text-text-2 hover:bg-surface-2 hover:text-text"
        >
          {collapsed ? (
            <PanelLeftOpen className="h-4 w-4 shrink-0" aria-hidden="true" />
          ) : (
            <>
              <PanelLeftClose className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>Collapse</span>
            </>
          )}
        </button>
      </div>
    </nav>
  )

  return (
    <div className="min-h-screen bg-bg text-text flex flex-col">
      <IdleGuard />
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />

      {/* Top bar (56px) */}
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-4 border-b border-border bg-surface px-4">
        <div className="flex items-center gap-3">
          <button
            type="button"
            aria-label="Open menu"
            onClick={() => setMobileOpen(true)}
            className="rounded-sm p-1.5 text-text-2 hover:bg-surface-2 lg:hidden"
          >
            <Menu className="h-5 w-5" aria-hidden="true" />
          </button>
          <Link to="/" className="flex items-center gap-2 font-semibold text-text">
            <svg width="24" height="24" viewBox="0 0 64 64" fill="none" aria-hidden="true">
              <circle cx="32" cy="32" r="28" stroke="var(--accent)" strokeWidth="4" />
              <circle cx="32" cy="18" r="5" fill="var(--accent)" />
              <circle cx="18" cy="44" r="5" fill="var(--accent)" />
              <circle cx="46" cy="44" r="5" fill="var(--accent)" />
              <line x1="32" y1="23" x2="18" y2="39" stroke="var(--accent)" strokeWidth="3" />
              <line x1="32" y1="23" x2="46" y2="39" stroke="var(--accent)" strokeWidth="3" />
              <line x1="23" y1="44" x2="41" y2="44" stroke="var(--accent)" strokeWidth="3" />
            </svg>
            <span>{t('app_name')}</span>
          </Link>
          {settings.org_name && (
            <span className="hidden sm:inline-block rounded-pill bg-surface-2 px-2.5 py-0.5 text-2xs font-medium text-text-2">
              {settings.org_name}
            </span>
          )}
        </div>

        {/* Center search */}
        <button
          type="button"
          onClick={() => setPaletteOpen(true)}
          className="hidden md:flex h-9 w-full max-w-md items-center gap-2 rounded-sm border border-border-strong bg-surface-2 px-3 text-xs text-text-3 hover:border-accent"
        >
          <Search className="h-3.5 w-3.5" aria-hidden="true" />
          <span className="truncate">{t('nav.search_placeholder')}</span>
        </button>

        {/* Right controls */}
        <div className="flex items-center gap-2">
          <LiveIndicator status={liveStatus} />
          <NotificationBell />
          <ThemeToggle />
          {user && (
            <div className="flex items-center gap-2 border-l border-border pl-2">
              <div className="hidden sm:block text-right">
                <p className="text-xs font-medium text-text leading-tight">{user.full_name}</p>
                <p className="text-2xs text-text-3 leading-tight">{user.role.replace('_', ' ')}</p>
              </div>
              <button
                type="button"
                aria-label={t('auth.logout')}
                title={t('auth.logout')}
                onClick={() => void handleLogout()}
                className="rounded-sm p-1.5 text-text-2 hover:bg-surface-2 hover:text-danger"
              >
                <LogOut className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          )}
        </div>
      </header>

      <div className="flex flex-1">
        {/* Desktop Sidebar */}
        <aside
          className={cn(
            'hidden lg:block shrink-0 border-r border-border bg-surface transition-all duration-150',
            collapsed ? 'w-16' : 'w-60',
          )}
        >
          {renderSidebarContent()}
        </aside>

        {/* Mobile drawer */}
        {mobileOpen && (
          <div className="fixed inset-0 z-50 flex lg:hidden">
            <div
              className="fixed inset-0 bg-black/40"
              onClick={() => setMobileOpen(false)}
              aria-hidden="true"
            />
            <aside className="relative z-10 flex w-64 flex-col bg-surface border-r border-border">
              <div className="flex h-14 items-center justify-between border-b border-border px-4">
                <span className="font-semibold text-text">{t('app_name')}</span>
                <button
                  type="button"
                  aria-label="Close menu"
                  onClick={() => setMobileOpen(false)}
                  className="rounded-sm p-1 text-text-2 hover:bg-surface-2"
                >
                  <X className="h-5 w-5" aria-hidden="true" />
                </button>
              </div>
              <div className="flex-1 overflow-y-auto">{renderSidebarContent()}</div>
            </aside>
          </div>
        )}

        {/* Main content */}
        <main className="flex-1 overflow-x-hidden">
          <div className="mx-auto max-w-[1440px] p-6">{children}</div>
        </main>
      </div>
    </div>
  )
}
