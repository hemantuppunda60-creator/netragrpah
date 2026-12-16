import * as React from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { KeyRound, SlidersHorizontal } from 'lucide-react'
import { api, HttpError } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { toast } from '../../store/toast'
import { PageHeader } from '../../components/layout/AppShell'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Dialog } from '../../components/ui/Dialog'
import { Input } from '../../components/ui/Input'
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
  const { user, hasPermission, logout } = useAuthStore()
  const navigate = useNavigate()
  const firstName = user?.full_name.split(' ')[0] ?? 'Officer'

  const [pwOpen, setPwOpen] = React.useState(false)
  const [currentPassword, setCurrentPassword] = React.useState('')
  const [newPassword, setNewPassword] = React.useState('')
  const [confirmPassword, setConfirmPassword] = React.useState('')

  const changePwMut = useMutation({
    mutationFn: () =>
      api.post('/auth/password', {
        current_password: currentPassword,
        new_password: newPassword,
      }),
    onSuccess: async () => {
      toast.success('Password updated', 'Please sign in with your new password.')
      setPwOpen(false)
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      await logout()
      navigate('/login')
    },
    onError: (err) => {
      toast.error('Password change failed', err instanceof HttpError ? err.message : undefined)
    },
  })

  const { data, isLoading } = useQuery({
    queryKey: ['dashboard', 'layout'],
    queryFn: () => api.get<DashboardLayoutResponse>('/dashboard/layout'),
  })

  const canSubmitPw =
    currentPassword.length > 0 && newPassword.length >= 8 && newPassword === confirmPassword

  return (
    <div>
      <PageHeader
        title={`${getGreeting()}, ${firstName}`}
        subtitle="Workspace overview"
        actions={
          <div className="flex items-center gap-2">
            {user && <Badge variant="accent">{user.role.replace('_', ' ')}</Badge>}
            {user?.branch && <Badge variant="neutral">{user.branch.code}</Badge>}
            <Button variant="secondary" size="sm" onClick={() => setPwOpen(true)}>
              <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Change password</span>
            </Button>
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

      <Dialog
        open={pwOpen}
        onClose={() => setPwOpen(false)}
        title="Change password"
        description="Enter your current password and choose a new password (at least 8 characters)."
        footer={
          <>
            <Button variant="secondary" onClick={() => setPwOpen(false)}>
              Cancel
            </Button>
            <Button
              disabled={!canSubmitPw}
              loading={changePwMut.isPending}
              onClick={() => changePwMut.mutate()}
            >
              Update password
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <Input
            label="Current password"
            type="password"
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
            autoComplete="current-password"
          />
          <Input
            label="New password"
            type="password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            autoComplete="new-password"
          />
          <Input
            label="Confirm new password"
            type="password"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            autoComplete="new-password"
            error={
              confirmPassword && newPassword !== confirmPassword
                ? 'Passwords do not match'
                : undefined
            }
          />
        </div>
      </Dialog>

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
