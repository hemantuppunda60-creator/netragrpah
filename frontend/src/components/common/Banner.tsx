import * as React from 'react'
import { AlertCircle, AlertTriangle, Info } from 'lucide-react'
import { cn } from '../../lib/cn'

export type BannerVariant = 'info' | 'warning' | 'danger'

export interface BannerProps {
  variant?: BannerVariant
  title: string
  description?: string
  action?: React.ReactNode
  className?: string
}

const styles: Record<BannerVariant, string> = {
  info:    'border-accent/30 bg-accent-soft text-text',
  warning: 'border-warning/40 bg-warning-soft text-text',
  danger:  'border-danger/40 bg-danger-soft text-danger',
}

const icons: Record<BannerVariant, typeof Info> = {
  info:    Info,
  warning: AlertTriangle,
  danger:  AlertCircle,
}

export function Banner({ variant = 'info', title, description, action, className }: BannerProps) {
  const Icon = icons[variant]
  return (
    <div
      role={variant === 'danger' ? 'alert' : 'status'}
      className={cn(
        'flex flex-wrap items-center justify-between gap-3 rounded-md border px-4 py-3 text-sm',
        styles[variant],
        className,
      )}
    >
      <div className="flex items-start gap-2.5">
        <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <div>
          <p className="font-medium">{title}</p>
          {description && <p className="mt-0.5 text-xs opacity-90">{description}</p>}
        </div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  )
}
