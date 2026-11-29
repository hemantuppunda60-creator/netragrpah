import { cn } from '../../lib/cn'

export type LiveStatus = 'connected' | 'reconnecting' | 'disconnected'

export function LiveIndicator({
  status = 'connected',
  className,
}: {
  status?: LiveStatus
  className?: string
}) {
  const label =
    status === 'connected'
      ? 'Live updates connected'
      : status === 'reconnecting'
        ? 'Reconnecting to live updates…'
        : 'Live updates offline'

  return (
    <div
      title={label}
      aria-label={label}
      className={cn('inline-flex items-center gap-1.5 text-2xs text-text-2', className)}
    >
      <span
        className={cn(
          'h-2 w-2 rounded-pill',
          status === 'connected' && 'bg-success',
          status === 'reconnecting' && 'bg-warning animate-pulse',
          status === 'disconnected' && 'bg-text-3',
        )}
        aria-hidden="true"
      />
      <span className="hidden md:inline">Live</span>
    </div>
  )
}
