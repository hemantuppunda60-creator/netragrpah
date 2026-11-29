import { useAuthStore } from '../store/auth'
import { PageHeader } from '../components/layout/AppShell'
import { Badge } from '../components/ui/Badge'
import { StatCard } from '../components/common/StatCard'
import { Banner } from '../components/common/Banner'

export function DashboardStubPage() {
  const { user } = useAuthStore()
  const firstName = user?.full_name.split(' ')[0] ?? 'Officer'

  return (
    <div>
      <PageHeader
        title={`Good day, ${firstName}`}
        subtitle="Workspace overview"
        actions={
          user && (
            <div className="flex items-center gap-2">
              <Badge variant="accent">{user.role.replace('_', ' ')}</Badge>
              {user.branch && <Badge variant="neutral">{user.branch.code}</Badge>}
            </div>
          )
        }
      />

      <Banner
        variant="info"
        title="Foundation ready"
        description="Dynamic dashboards and configuration screens will be activated in Milestone 2."
        className="mb-6"
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard title="Open cases" value={null} />
        <StatCard title="People in registry" value={null} />
        <StatCard title="Cross-branch alerts" value={null} />
        <StatCard title="Pending approvals" value={null} />
      </div>
    </div>
  )
}
