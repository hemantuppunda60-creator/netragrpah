import * as React from 'react'
import { Bell } from 'lucide-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { api } from '../../api/client'
import { useAuthStore } from '../../store/auth'

interface NotificationItem {
  id: string
  kind: string
  title: string
  body: string | null
  link: string | null
  data: Record<string, unknown>
  read_at: string | null
  created_at: string
}

function renderNotifLabel(n: NotificationItem): string {
  const code = typeof n.data?.case_code === 'string' ? n.data.case_code : ''
  switch (n.kind) {
    case 'cross_alert':
      return `Cross-branch match${code ? ` in ${code}` : ''}`
    case 'access_request':
      return `Access requested${code ? ` for ${code}` : ''}`
    case 'access_decision':
      return n.title.includes('approved')
        ? `Access approved${code ? ` for ${code}` : ''}`
        : `Access request updated${code ? ` for ${code}` : ''}`
    default:
      return n.title
  }
}

export function NotificationBell({ count }: { count?: number }) {
  const [open, setOpen] = React.useState(false)
  const user = useAuthStore((s) => s.user)
  const navigate = useNavigate()
  const qc = useQueryClient()

  const notifQ = useQuery({
    queryKey: ['notifications', 'bell'],
    queryFn: () =>
      api.get<{ items: NotificationItem[]; unread_count: number }>('/notifications?page_size=20'),
    enabled: Boolean(user),
    refetchInterval: 60_000,
  })

  const markReadMut = useMutation({
    mutationFn: (id: string) => api.post(`/notifications/${id}/read`, {}),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['notifications'] }),
  })

  const markAllMut = useMutation({
    mutationFn: () => api.post('/notifications/read-all', {}),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['notifications'] }),
  })

  const unread = count ?? notifQ.data?.unread_count ?? 0
  const items = notifQ.data?.items ?? []

  return (
    <div className="relative">
      <button
        type="button"
        aria-label="Notifications"
        title="Notifications"
        onClick={() => setOpen((v) => !v)}
        className="relative rounded-sm p-1.5 text-text-2 hover:bg-surface-2 hover:text-text"
      >
        <Bell className="h-4 w-4" aria-hidden="true" />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-[16px] items-center justify-center rounded-pill bg-danger px-1 text-[10px] font-semibold text-white tabular-nums">
            {unread > 99 ? '99+' : unread}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 z-50 mt-2 w-80 rounded-md border border-border bg-surface shadow-lg">
          <div className="flex items-center justify-between border-b border-border px-3 py-2">
            <span className="text-xs font-semibold text-text">Notifications</span>
            {unread > 0 && (
              <button
                type="button"
                onClick={() => markAllMut.mutate()}
                className="text-[11px] font-medium text-accent hover:underline"
              >
                Mark all read
              </button>
            )}
          </div>
          <div className="max-h-80 divide-y divide-border overflow-y-auto">
            {items.length === 0 ? (
              <div className="p-4 text-center text-xs text-text-3">No notifications</div>
            ) : (
              items.map((n) => (
                <button
                  key={n.id}
                  type="button"
                  onClick={() => {
                    if (!n.read_at) markReadMut.mutate(n.id)
                    setOpen(false)
                    if (n.link) navigate(n.link)
                  }}
                  className="flex w-full items-start gap-2 px-3 py-2.5 text-left text-xs hover:bg-surface-2"
                >
                  <span
                    className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${
                      n.read_at ? 'bg-transparent' : 'bg-accent'
                    }`}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="font-medium text-text">{renderNotifLabel(n)}</div>
                    <div className="text-[11px] text-text-3">
                      {new Date(n.created_at).toLocaleString()}
                    </div>
                  </div>
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  )
}
