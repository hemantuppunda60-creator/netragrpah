import { AlertCircle, CheckCircle2, Info, AlertTriangle, X } from 'lucide-react'
import { useToastStore, type ToastVariant } from '../../store/toast'
import { cn } from '../../lib/cn'

const icons: Record<ToastVariant, typeof Info> = {
  info: Info,
  success: CheckCircle2,
  warning: AlertTriangle,
  danger: AlertCircle,
}

const styles: Record<ToastVariant, string> = {
  info: 'border-border bg-surface text-text',
  success: 'border-success/30 bg-surface text-text',
  warning: 'border-warning/30 bg-surface text-text',
  danger: 'border-danger/40 bg-danger-soft text-danger',
}

export function Toaster() {
  const { toasts, dismiss } = useToastStore()

  return (
    <div
      aria-live="polite"
      className="fixed bottom-4 right-4 z-50 flex w-full max-w-sm flex-col gap-2 pointer-events-none"
    >
      {toasts.map((t) => {
        const Icon = icons[t.variant]
        return (
          <div
            key={t.id}
            role="status"
            className={cn(
              'pointer-events-auto flex items-start gap-3 rounded-md border p-3.5 shadow-pop animate-slide-up',
              styles[t.variant],
            )}
          >
            <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <div className="flex-1 text-sm">
              <p className="font-medium">{t.title}</p>
              {t.description && <p className="mt-0.5 text-xs opacity-90">{t.description}</p>}
            </div>
            <button
              type="button"
              aria-label="Dismiss notification"
              onClick={() => dismiss(t.id)}
              className="rounded-sm p-0.5 opacity-70 hover:opacity-100"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        )
      })}
    </div>
  )
}
