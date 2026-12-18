import { useQuery } from '@tanstack/react-query'
import { CheckCircle2, Circle } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../../api/client'
import { Card, CardHeader } from '../../components/ui/Card'
import { Badge, StatusBadge } from '../../components/ui/Badge'
import { EmptyState } from '../../components/common/EmptyState'
import { Skeleton } from '../../components/common/Skeletons'
import { StatCard } from '../../components/common/StatCard'
import type { WidgetLayoutSpec } from './widgetLayout'

interface WidgetResponse {
  state: 'ok' | 'empty'
  data: Record<string, unknown>
  generated_at: string
}

const WIDGET_META: Record<string, { title: string; emptyTitle: string; emptyDesc: string }> = {
  onboarding_checklist: { title: 'Setup checklist', emptyTitle: 'All done', emptyDesc: '' },
  kpi_cases: { title: 'Cases', emptyTitle: 'No cases yet', emptyDesc: 'Create a case to get started.' },
  kpi_registry: { title: 'Registry', emptyTitle: 'The registry is empty', emptyDesc: 'Import records to populate the registry.' },
  kpi_alerts: { title: 'Cross-branch alerts', emptyTitle: 'Nothing needs attention', emptyDesc: 'No open alerts or pending requests.' },
  my_cases: { title: 'My recent cases', emptyTitle: 'You have no cases', emptyDesc: 'Cases assigned to you will appear here.' },
  recent_activity: { title: 'Recent activity', emptyTitle: 'Activity will appear here', emptyDesc: 'Case and analysis updates will show here.' },
  attention_people: { title: 'Attention ranking', emptyTitle: 'No rankings yet', emptyDesc: 'Run an analysis on a case to see this.' },
  flagged_patterns: { title: 'Flagged patterns', emptyTitle: 'No patterns flagged', emptyDesc: 'Financial and network flags will appear here.' },
  cases_by_status: { title: 'Cases by status', emptyTitle: 'No cases yet', emptyDesc: 'Status breakdown appears once cases exist.' },
  crimes_over_time: { title: 'Crimes over time', emptyTitle: 'No data for this period', emptyDesc: 'Case counts over time will appear here.' },
  crime_types: { title: 'Crime types', emptyTitle: 'No cases yet', emptyDesc: 'Crime category counts will appear here.' },
  hotspot_mini: { title: 'Hotspot map', emptyTitle: 'No locations recorded yet', emptyDesc: 'Cases with coordinates will appear on the map.' },
  ingest_queue: { title: 'Ingest queue', emptyTitle: 'No files are being processed', emptyDesc: 'Uploaded evidence jobs will show here.' },
  import_jobs: { title: 'Recent imports', emptyTitle: 'No imports yet', emptyDesc: 'Bulk import jobs will appear here.' },
  system_health: { title: 'System health', emptyTitle: 'No health data', emptyDesc: '' },
  audit_recent: { title: 'Recent audit entries', emptyTitle: 'No audit entries', emptyDesc: 'Audit events will appear here.' },
  assistant_shortcut: { title: 'Assistant shortcuts', emptyTitle: 'Assistant', emptyDesc: '' },
  my_tasks: { title: 'My tasks', emptyTitle: 'No tasks assigned', emptyDesc: 'Tasks assigned to you in cases will appear here.' },
  task_status_counts: { title: 'Task status counts', emptyTitle: 'No tasks yet', emptyDesc: 'Aggregate task counts by status appear here.' },
}

export function DashboardWidgetCard({
  widget,
  previewOnly = false,
}: {
  widget: WidgetLayoutSpec
  previewOnly?: boolean
}) {
  const meta = WIDGET_META[widget.key] ?? {
    title: widget.key,
    emptyTitle: 'No data yet',
    emptyDesc: '',
  }

  const { data, isLoading } = useQuery({
    queryKey: ['dashboard', 'widget', widget.key],
    queryFn: () => api.get<WidgetResponse>(`/dashboard/widgets/${widget.key}`),
    enabled: !previewOnly,
  })

  if (previewOnly) {
    return (
      <Card className="h-full">
        <CardHeader title={meta.title} />
        <EmptyState title={meta.emptyTitle} description={meta.emptyDesc || 'Widget preview'} />
      </Card>
    )
  }

  if (isLoading) {
    return (
      <Card className="h-full">
        <CardHeader title={meta.title} />
        <Skeleton className="h-24 w-full" />
      </Card>
    )
  }

  if (!data || data.state === 'empty') {
    if (widget.key.startsWith('kpi_')) {
      return <StatCard title={meta.title} value={null} delta={meta.emptyTitle} className="h-full" />
    }
    return (
      <Card className="h-full">
        <CardHeader title={meta.title} />
        <EmptyState title={meta.emptyTitle} description={meta.emptyDesc} />
      </Card>
    )
  }

  if (widget.key === 'onboarding_checklist') {
    const steps = (data.data.steps as { key: string; done: boolean }[]) ?? []
    const labels: Record<string, { text: string; to: string }> = {
      org_units: { text: 'Create organisation units (state, districts, branches)', to: '/admin/org' },
      users: { text: 'Create user accounts and assign roles', to: '/admin/users' },
      settings: { text: 'Review system settings and option lists', to: '/admin/config' },
      import: { text: 'Import initial registry records', to: '/import' },
    }
    return (
      <Card>
        <CardHeader title={meta.title} subtitle="Complete these steps to configure your workspace" />
        <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {steps.map((s) => {
            const info = labels[s.key] ?? { text: s.key, to: '/' }
            return (
              <li key={s.key}>
                <Link
                  to={info.to}
                  className="flex items-center gap-2.5 rounded-sm border border-border px-3 py-2 text-sm hover:bg-surface-2"
                >
                  {s.done ? (
                    <CheckCircle2 className="h-4 w-4 text-success shrink-0" aria-hidden="true" />
                  ) : (
                    <Circle className="h-4 w-4 text-text-3 shrink-0" aria-hidden="true" />
                  )}
                  <span className={s.done ? 'line-through text-text-3' : 'text-text'}>
                    {info.text}
                  </span>
                </Link>
              </li>
            )
          })}
        </ul>
      </Card>
    )
  }

  if (widget.key === 'kpi_registry') {
    const total = (data.data.total as number) ?? 0
    const idents = (data.data.identifiers as number) ?? 0
    return (
      <StatCard
        title={meta.title}
        value={total}
        delta={`${idents} identifiers`}
        className="h-full"
      />
    )
  }

  if (widget.key === 'kpi_cases') {
    const total = (data.data.total as number) ?? 0
    const byStatus = (data.data.by_status as Record<string, number>) ?? {}
    const openCount = byStatus.open ?? 0
    return (
      <StatCard
        title={meta.title}
        value={total}
        delta={`${openCount} open`}
        className="h-full"
      />
    )
  }

  if (widget.key === 'import_jobs') {
    const items =
      (data.data.items as {
        id: string
        record_type: string
        filename: string
        status: string
        ok_rows: number | null
      }[]) ?? []
    return (
      <Card className="h-full">
        <CardHeader
          title={meta.title}
          actions={
            <Link to="/import" className="text-xs font-medium text-accent hover:underline">
              New import
            </Link>
          }
        />
        <ul className="divide-y divide-border text-xs">
          {items.map((job) => (
            <li key={job.id} className="flex items-center justify-between py-2">
              <div className="truncate">
                <span className="font-medium text-text">{job.filename}</span>
                <span className="ml-2 text-text-3">{job.record_type}</span>
              </div>
              <StatusBadge status={job.status} label={`${job.status} (${job.ok_rows ?? 0})`} />
            </li>
          ))}
        </ul>
      </Card>
    )
  }

  if (widget.key === 'system_health') {
    const services = (data.data.services as { name: string; status: string }[]) ?? []
    return (
      <Card className="h-full">
        <CardHeader title={meta.title} />
        <div className="flex flex-wrap gap-2">
          {services.map((s) => (
            <Badge key={s.name} variant={s.status === 'ok' ? 'success' : 'danger'}>
              {s.name}: {s.status}
            </Badge>
          ))}
        </div>
      </Card>
    )
  }

  if (widget.key === 'audit_recent') {
    const items =
      (data.data.items as { id: number; officer_id: string | null; action: string; outcome: string }[]) ??
      []
    return (
      <Card className="h-full">
        <CardHeader
          title={meta.title}
          actions={
            <Link to="/admin/audit" className="text-xs font-medium text-accent hover:underline">
              View all
            </Link>
          }
        />
        <ul className="divide-y divide-border text-xs">
          {items.map((item) => (
            <li key={item.id} className="flex items-center justify-between py-2">
              <div>
                <span className="font-mono text-text">{item.action}</span>
                <span className="ml-2 text-text-3">{item.officer_id ?? 'system'}</span>
              </div>
              <StatusBadge status={item.outcome === 'allowed' ? 'done' : 'failed'} label={item.outcome} />
            </li>
          ))}
        </ul>
      </Card>
    )
  }

  if (widget.key === 'assistant_shortcut') {
    const prompts = (data.data.prompts as string[]) ?? []
    return (
      <Card className="h-full">
        <CardHeader title={meta.title} />
        <div className="flex flex-wrap gap-2">
          {prompts.map((p) => (
            <Badge key={p} variant="accent">
              {p}
            </Badge>
          ))}
        </div>
      </Card>
    )
  }

  if (widget.key === 'kpi_alerts') {
    const newAlerts = Number(data.data.new_alerts ?? 0)
    const pendingReqs = Number(data.data.pending_requests ?? 0)
    return (
      <StatCard
        title={meta.title}
        value={newAlerts + pendingReqs}
        delta={`${newAlerts} alerts · ${pendingReqs} requests`}
        className="h-full"
      />
    )
  }

  if (widget.key === 'my_cases' || widget.key === 'recent_cases') {
    const items =
      (data.data.items as Array<{ id: string; case_code: string; title: string; status: string }>) ?? []
    return (
      <Card className="h-full">
        <CardHeader title={meta.title} />
        <ul className="divide-y divide-border text-xs">
          {items.map((c) => (
            <li key={c.id} className="flex items-center justify-between py-2">
              <Link to={`/cases/${c.id}`} className="font-medium text-accent hover:underline">
                {c.case_code} — {c.title}
              </Link>
              <Badge variant="neutral">{c.status}</Badge>
            </li>
          ))}
        </ul>
      </Card>
    )
  }

  if (widget.key === 'recent_activity') {
    const items =
      (data.data.items as Array<{ id: string; case_code: string; label: string; ts: string }>) ?? []
    return (
      <Card className="h-full">
        <CardHeader title={meta.title} />
        <ul className="divide-y divide-border text-xs">
          {items.map((item) => (
            <li key={item.id} className="flex items-center justify-between py-2">
              <span className="text-text">
                <span className="font-semibold">{item.case_code}:</span> {item.label}
              </span>
              <span className="text-text-3">{new Date(item.ts).toLocaleDateString()}</span>
            </li>
          ))}
        </ul>
      </Card>
    )
  }

  if (widget.key === 'attention_people') {
    const items =
      (data.data.items as Array<{ key: string; label: string; case_code: string; attention: number; reasons: string[] }>) ?? []
    return (
      <Card className="h-full">
        <CardHeader title={meta.title} />
        <ul className="divide-y divide-border text-xs">
          {items.map((p) => (
            <li key={`${p.case_code}-${p.key}`} className="py-2 space-y-0.5">
              <div className="flex items-center justify-between">
                <span className="font-medium text-text">{p.label}</span>
                <Badge variant="accent">{p.attention}</Badge>
              </div>
              <div className="text-text-3">{p.case_code} · {p.reasons[0] ?? 'Connected'}</div>
            </li>
          ))}
        </ul>
      </Card>
    )
  }

  if (widget.key === 'flagged_patterns') {
    const items =
      (data.data.items as Array<{ id: string; kind: string; case_code: string; subject: string; reason: string }>) ?? []
    return (
      <Card className="h-full">
        <CardHeader title={meta.title} />
        <ul className="divide-y divide-border text-xs">
          {items.map((f) => (
            <li key={f.id} className="py-2 space-y-0.5">
              <div className="flex items-center justify-between">
                <Badge variant="warning">{f.kind}</Badge>
                <Link to={`/cases/${encodeURIComponent(f.case_code)}`} className="text-accent hover:underline">
                  {f.case_code}
                </Link>
              </div>
              <div className="text-text-2">{f.reason}</div>
            </li>
          ))}
        </ul>
      </Card>
    )
  }

  if (widget.key === 'cases_by_status' || widget.key === 'crime_types') {
    const items = (data.data.items as Array<{ key: string; label: string; count: number }>) ?? []
    return (
      <Card className="h-full">
        <CardHeader title={meta.title} />
        <div className="space-y-2 text-xs">
          {items.map((it) => (
            <div key={it.key} className="flex items-center justify-between">
              <span className="text-text-2">{it.label}</span>
              <Badge variant="neutral">{it.count}</Badge>
            </div>
          ))}
        </div>
      </Card>
    )
  }

  if (widget.key === 'crimes_over_time') {
    const points = (data.data.points as Array<{ period: string; count: number }>) ?? []
    const maxC = Math.max(1, ...points.map((p) => p.count))
    return (
      <Card className="h-full">
        <CardHeader title={meta.title} />
        <div className="flex items-end gap-2 h-24 pt-2">
          {points.map((p) => (
            <div key={p.period} className="flex flex-1 flex-col items-center gap-1">
              <div
                className="w-full rounded-t bg-accent/80"
                style={{ height: `${Math.max(8, (p.count / maxC) * 64)}px` }}
                title={`${p.period}: ${p.count}`}
              />
              <span className="text-[10px] text-text-3">{p.period.slice(5)}</span>
            </div>
          ))}
        </div>
      </Card>
    )
  }

  if (widget.key === 'my_tasks') {
    const items =
      (data.data.items as Array<{
        id: string
        case_code: string
        title: string
        priority: string
        status: string
        due_date: string | null
        is_overdue: boolean
      }>) ?? []
    const overdueCount = (data.data.overdue_count as number) ?? 0
    return (
      <Card className="h-full">
        <CardHeader
          title={meta.title}
          actions={
            overdueCount > 0 ? <Badge variant="danger">{overdueCount} overdue</Badge> : undefined
          }
        />
        <ul className="divide-y divide-border text-xs">
          {items.map((t) => (
            <li key={t.id} className="flex items-center justify-between gap-2 py-2">
              <div className="min-w-0">
                <Link
                  to={`/cases/${encodeURIComponent(t.case_code)}?tab=tasks`}
                  className="block truncate font-medium text-accent hover:underline"
                >
                  {t.title}
                </Link>
                <span className="text-text-3">
                  {t.case_code}
                  {t.due_date ? ` · Due ${t.due_date}` : ''}
                </span>
              </div>
              <div className="flex shrink-0 items-center gap-1.5">
                {t.is_overdue && <Badge variant="danger">Overdue</Badge>}
                <Badge variant={t.status === 'Completed' ? 'success' : t.status === 'Testing' ? 'warning' : 'accent'}>
                  {t.status}
                </Badge>
              </div>
            </li>
          ))}
        </ul>
      </Card>
    )
  }

  if (widget.key === 'task_status_counts') {
    const counts = (data.data.counts as Record<string, number>) ?? {}
    const overdue = (data.data.overdue as number) ?? 0
    return (
      <Card className="h-full">
        <CardHeader
          title={meta.title}
          actions={overdue > 0 ? <Badge variant="danger">{overdue} overdue</Badge> : undefined}
        />
        <div className="grid grid-cols-2 gap-2 text-xs">
          {(['To Do', 'In Progress', 'Testing', 'Completed'] as const).map((st) => (
            <div
              key={st}
              className="flex items-center justify-between rounded border border-border bg-surface-2 px-3 py-2"
            >
              <span className="text-text-2">{st}</span>
              <span className="font-mono font-semibold text-text">{counts[st] ?? 0}</span>
            </div>
          ))}
        </div>
      </Card>
    )
  }

  return (
    <Card className="h-full">
      <CardHeader title={meta.title} />
      <EmptyState title={meta.emptyTitle} description={meta.emptyDesc} />
    </Card>
  )
}
