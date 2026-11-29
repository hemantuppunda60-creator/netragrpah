import * as React from 'react'
import { cn } from '../../lib/cn'

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  padding?: 'md' | 'lg' | 'none'
}

export function Card({ className, padding = 'md', children, ...props }: CardProps) {
  const padClass = padding === 'none' ? '' : padding === 'lg' ? 'p-6' : 'p-4'
  return (
    <div
      className={cn(
        'rounded-md border border-border bg-surface shadow-sm',
        padClass,
        className,
      )}
      {...props}
    >
      {children}
    </div>
  )
}

export function CardHeader({
  title,
  actions,
  subtitle,
  className,
}: {
  title: React.ReactNode
  subtitle?: React.ReactNode
  actions?: React.ReactNode
  className?: string
}) {
  return (
    <div className={cn('mb-3 flex items-start justify-between gap-4', className)}>
      <div>
        <h3 className="text-md font-semibold text-text">{title}</h3>
        {subtitle && <p className="mt-0.5 text-xs text-text-2">{subtitle}</p>}
      </div>
      {actions && <div className="flex items-center gap-2 shrink-0">{actions}</div>}
    </div>
  )
}
