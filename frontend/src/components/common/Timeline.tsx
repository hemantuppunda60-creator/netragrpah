import { formatDistanceToNow } from 'date-fns'
import { cn } from '../../lib/cn'

export interface TimelineItem {
  id: string
  timestamp: string | Date
  text: string
  meta?: string
}

export function Timeline({ items, className }: { items: TimelineItem[]; className?: string }) {
  return (
    <ol className={cn('relative border-l border-border pl-4 space-y-4', className)}>
      {items.map((item) => {
        const dt = typeof item.timestamp === 'string' ? new Date(item.timestamp) : item.timestamp
        const relative = Number.isNaN(dt.getTime())
          ? ''
          : formatDistanceToNow(dt, { addSuffix: true })
        const absolute = Number.isNaN(dt.getTime()) ? String(item.timestamp) : dt.toLocaleString()

        return (
          <li key={item.id} className="relative">
            <span
              className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-pill border-2 border-surface bg-accent"
              aria-hidden="true"
            />
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className="text-sm text-text">{item.text}</p>
              <time
                dateTime={dt.toISOString()}
                title={absolute}
                className="text-2xs text-text-3 whitespace-nowrap"
              >
                {relative}
              </time>
            </div>
            {item.meta && <p className="mt-0.5 text-2xs text-text-2">{item.meta}</p>}
          </li>
        )
      })}
    </ol>
  )
}
