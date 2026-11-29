import { cn } from '../../lib/cn'

export interface TabItem {
  key: string
  label: string
  badge?: string | number
}

export interface TabsProps {
  items: TabItem[]
  activeKey: string
  onChange: (key: string) => void
  className?: string
}

export function Tabs({ items, activeKey, onChange, className }: TabsProps) {
  return (
    <div
      role="tablist"
      className={cn(
        'flex items-center gap-6 overflow-x-auto border-b border-border',
        className,
      )}
    >
      {items.map((item) => {
        const active = item.key === activeKey
        return (
          <button
            key={item.key}
            role="tab"
            type="button"
            aria-selected={active}
            onClick={() => onChange(item.key)}
            className={cn(
              'relative -mb-px flex shrink-0 items-center gap-2 border-b-2 py-2.5 text-sm font-medium transition-colors duration-150',
              active
                ? 'border-accent text-accent'
                : 'border-transparent text-text-2 hover:text-text',
            )}
          >
            <span>{item.label}</span>
            {item.badge !== undefined && (
              <span className="rounded-pill bg-surface-2 px-1.5 py-0.5 text-2xs text-text-2 tabular-nums">
                {item.badge}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}
