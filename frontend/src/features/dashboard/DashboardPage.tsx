import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { SlidersHorizontal } from 'lucide-react'
import { api } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { PageHeader } from '../../components/layout/AppShell'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Skeleton } from '../../components/common/Skeletons'
import { DashboardWidgetCard } from './DashboardWidgetCard'
import { sizeToColSpan, type WidgetLayoutSpec } from './widgetLayout'

interface DashboardLayoutResponse {
  widgets: WidgetLayoutSpec[]
}

function getGreeting(): string {
  const hour = new Date().getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  return 'Good evening'
}

export function DashboardPage() {
  const { user, hasPermission } = useAuthStore()
  const firstName = user?.full_name.split(' ')[0] ?? 'Officer'

  const { data, isLoading } = useQuery({
    queryKey: ['dashboard', 'layout'],
    queryFn: () => api.get<DashboardLayoutResponse>('/dashboard/layout'),
  })

  return (
    <div>
      <PageHeader
        title={`${getGreeting()}, ${firstName}`}
        subtitle="Workspace overview"
        actions={
          <div className="flex items-center gap-2">
            {user && <Badge variant="accent">{user.role.replace('_', ' ')}</Badge>}
            {user?.branch && <Badge variant="neutral">{user.branch.code}</Badge>}
            {hasPermission('admin.dashboards') && (
              <Link to="/admin/dashboards">
                <Button variant="secondary" size="sm">
                  <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Customise</span>
                </Button>
              </Link>
            )}
          </div>
        }
      />

      {isLoading ? (
        <div className="grid grid-cols-12 gap-4">
          <Skeleton className="col-span-12 h-32" />
          <Skeleton className="col-span-12 lg:col-span-6 h-48" />
          <Skeleton className="col-span-12 lg:col-span-6 h-48" />
        </div>
      ) : (
        <div className="grid grid-cols-12 gap-4">
          {(data?.widgets ?? []).map((w) => (
            <div key={w.key} className={sizeToColSpan(w.size)}>
              <DashboardWidgetCard widget={w} />
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
