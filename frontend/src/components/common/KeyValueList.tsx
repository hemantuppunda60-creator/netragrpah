import * as React from 'react'
import { Lock } from 'lucide-react'
import { cn } from '../../lib/cn'

export interface KeyValueItem {
  label: string
  value: React.ReactNode
  mono?: boolean
  masked?: boolean
}

export function KeyValueList({ items, className }: { items: KeyValueItem[]; className?: string }) {
  return (
    <dl className={cn('grid grid-cols-1 gap-3 sm:grid-cols-2', className)}>
      {items.map((item) => (
        <div key={item.label} className="border-b border-border pb-2">
          <dt className="text-2xs font-medium text-text-2">{item.label}</dt>
          <dd
            className={cn(
              'mt-0.5 flex items-center gap-1.5 text-sm text-text',
              item.mono && 'font-mono text-xs',
              item.masked && 'border-b border-dotted border-text-3 w-fit',
            )}
            title={item.masked ? 'Restricted: not in your scope' : undefined}
          >
            {item.masked && <Lock className="h-3.5 w-3.5 text-text-3 shrink-0" aria-hidden="true" />}
            <span>{item.value ?? '—'}</span>
          </dd>
        </div>
      ))}
    </dl>
  )
}
