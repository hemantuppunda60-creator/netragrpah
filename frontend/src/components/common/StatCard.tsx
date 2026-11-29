import { cn } from '../../lib/cn'
import { Card } from '../ui/Card'
import { Skeleton } from './Skeletons'

export interface StatCardProps {
  title: string
  value: string | number | null
  delta?: string
  loading?: boolean
  onClick?: () => void
  className?: string
}

export function StatCard({ title, value, delta, loading, onClick, className }: StatCardProps) {
  const interactive = Boolean(onClick)
  return (
    <Card
      onClick={onClick}
      role={interactive ? 'button' : undefined}
      tabIndex={interactive ? 0 : undefined}
      onKeyDown={
        interactive
          ? (e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault()
                onClick?.()
              }
            }
          : undefined
      }
      className={cn(
        interactive && 'cursor-pointer transition-colors hover:border-border-strong',
        className,
      )}
    >
      <p className="text-xs font-medium text-text-2">{title}</p>
      {loading ? (
        <Skeleton className="mt-2 h-8 w-24" />
      ) : value === null || value === undefined ? (
        <p className="mt-2 text-sm text-text-3">No data yet</p>
      ) : (
        <p className="mt-1 text-xl font-semibold text-text tabular-nums">{value}</p>
      )}
      {delta && !loading && <p className="mt-1 text-2xs text-text-2">{delta}</p>}
    </Card>
  )
}
