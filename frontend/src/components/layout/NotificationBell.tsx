import { Bell } from 'lucide-react'

export function NotificationBell({ count = 0 }: { count?: number }) {
  return (
    <button
      type="button"
      aria-label="Notifications"
      title="Notifications"
      className="relative rounded-sm p-1.5 text-text-2 hover:bg-surface-2 hover:text-text"
    >
      <Bell className="h-4 w-4" aria-hidden="true" />
      {count > 0 && (
        <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-[16px] items-center justify-center rounded-pill bg-danger px-1 text-[10px] font-semibold text-white tabular-nums">
          {count > 99 ? '99+' : count}
        </span>
      )}
    </button>
  )
}
