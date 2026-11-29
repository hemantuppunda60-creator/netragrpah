import type { LucideIcon } from 'lucide-react'
import { Inbox } from 'lucide-react'
import { cn } from '../../lib/cn'
import { Button } from '../ui/Button'

export interface EmptyStateProps {
  icon?: LucideIcon
  title: string
  description: string
  actionLabel?: string
  onAction?: () => void
  linkLabel?: string
  onLink?: () => void
  className?: string
}

export function EmptyState({
  icon: Icon = Inbox,
  title,
  description,
  actionLabel,
  onAction,
  linkLabel,
  onLink,
  className,
}: EmptyStateProps) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center rounded-md border border-dashed border-border bg-surface px-6 py-12 text-center',
        className,
      )}
    >
      <Icon className="h-10 w-10 text-text-3 stroke-[1.5]" aria-hidden="true" />
      <h3 className="mt-3 text-md font-semibold text-text">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-text-2">{description}</p>
      {(actionLabel || linkLabel) && (
        <div className="mt-4 flex items-center gap-3">
          {actionLabel && onAction && (
            <Button variant="primary" size="sm" onClick={onAction}>
              {actionLabel}
            </Button>
          )}
          {linkLabel && onLink && (
            <Button variant="ghost" size="sm" onClick={onLink}>
              {linkLabel}
            </Button>
          )}
        </div>
      )}
    </div>
  )
}
