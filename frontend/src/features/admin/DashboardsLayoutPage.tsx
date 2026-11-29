import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Plus, Trash2 } from 'lucide-react'
import { api, HttpError } from '../../api/client'
import { PageHeader } from '../../components/layout/AppShell'
import { Card, CardHeader } from '../../components/ui/Card'
import { Button } from '../../components/ui/Button'
import { Select } from '../../components/ui/Select'
import { DashboardWidgetCard } from '../dashboard/DashboardWidgetCard'
import { sizeToColSpan, type WidgetLayoutSpec } from '../dashboard/widgetLayout'
import { toast } from '../../store/toast'

interface CatalogueItem {
  key: string
  title: string
  allowed_sizes: string[]
  required_permission: string | null
}

const ROLE_OPTIONS = [
  { value: 'station_operator', label: 'Station Operator' },
  { value: 'investigating_officer', label: 'Investigating Officer' },
  { value: 'crime_analyst', label: 'Crime Analyst' },
  { value: 'administrator', label: 'Administrator' },
]

export function DashboardsLayoutPage() {
  const queryClient = useQueryClient()
  const [role, setRole] = React.useState('administrator')
  const [widgets, setWidgets] = React.useState<WidgetLayoutSpec[]>([])

  const { data: catalogue } = useQuery({
    queryKey: ['config', 'widget-catalogue'],
    queryFn: () => api.get<CatalogueItem[]>('/config/widget-catalogue'),
  })

  const { data: layouts } = useQuery({
    queryKey: ['config', 'dashboard-layouts'],
    queryFn: () => api.get<Record<string, WidgetLayoutSpec[]>>('/config/dashboard-layouts'),
  })

  React.useEffect(() => {
    if (layouts && layouts[role]) {
      setWidgets(layouts[role])
    }
  }, [layouts, role])

  const saveMutation = useMutation({
    mutationFn: () => api.put(`/config/dashboard-layouts/${role}`, { widgets }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['config', 'dashboard-layouts'] })
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      toast.success('Dashboard layout saved')
    },
    onError: (err) => {
      toast.error('Could not save layout', err instanceof HttpError ? err.message : undefined)
    },
  })

  const move = (idx: number, delta: -1 | 1) => {
    const target = idx + delta
    if (target < 0 || target >= widgets.length) return
    const next = [...widgets]
    const [removed] = next.splice(idx, 1)
    next.splice(target, 0, removed)
    setWidgets(next)
  }

  const availableToAdd = (catalogue ?? []).filter(
    (c) => !widgets.some((w) => w.key === c.key),
  )

  return (
    <div>
      <PageHeader
        breadcrumb="Administration"
        title="Dashboards layout"
        subtitle="Customise the widgets shown on each role's dashboard."
        actions={
          <Button loading={saveMutation.isPending} onClick={() => saveMutation.mutate()}>
            Save layout
          </Button>
        }
      />

      <div className="mb-6 max-w-xs">
        <Select
          label="Role"
          options={ROLE_OPTIONS}
          value={role}
          onChange={(e) => setRole(e.target.value)}
        />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-1 space-y-4">
          <CardHeader title="Widgets" />
          <ul className="divide-y divide-border">
            {widgets.map((w, idx) => {
              const cat = catalogue?.find((c) => c.key === w.key)
              return (
                <li key={w.key} className="flex items-center justify-between gap-2 py-2.5 text-xs">
                  <div>
                    <p className="font-medium text-text">{cat?.title ?? w.key}</p>
                    <select
                      aria-label={`Size for ${w.key}`}
                      value={w.size}
                      onChange={(e) => {
                        const next = [...widgets]
                        next[idx] = { ...w, size: e.target.value }
                        setWidgets(next)
                      }}
                      className="mt-1 h-7 rounded-sm border border-border-strong bg-surface px-2 text-2xs"
                    >
                      {(cat?.allowed_sizes ?? ['sm', 'md', 'lg']).map((s) => (
                        <option key={s} value={s}>
                          Size: {s}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="flex items-center gap-1">
                    <Button variant="ghost" size="sm" disabled={idx === 0} onClick={() => move(idx, -1)} aria-label="Move up">
                      <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                    <Button variant="ghost" size="sm" disabled={idx === widgets.length - 1} onClick={() => move(idx, 1)} aria-label="Move down">
                      <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Remove ${w.key}`}
                      onClick={() => setWidgets(widgets.filter((_, i) => i !== idx))}
                    >
                      <Trash2 className="h-3.5 w-3.5 text-danger" aria-hidden="true" />
                    </Button>
                  </div>
                </li>
              )
            })}
          </ul>

          {availableToAdd.length > 0 && (
            <div className="border-t border-border pt-3">
              <p className="mb-2 text-2xs font-medium text-text-2">Add widget</p>
              <div className="flex flex-wrap gap-1.5">
                {availableToAdd.map((c) => (
                  <Button
                    key={c.key}
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      setWidgets([...widgets, { key: c.key, size: c.allowed_sizes[0] ?? 'md', props: {} }])
                    }
                  >
                    <Plus className="h-3 w-3" aria-hidden="true" />
                    <span>{c.title}</span>
                  </Button>
                ))}
              </div>
            </div>
          )}
        </Card>

        <div className="lg:col-span-2">
          <p className="mb-3 text-xs font-medium text-text-2">Live preview (empty states)</p>
          <div className="grid grid-cols-12 gap-4">
            {widgets.map((w) => (
              <div key={w.key} className={sizeToColSpan(w.size)}>
                <DashboardWidgetCard widget={w} previewOnly />
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
