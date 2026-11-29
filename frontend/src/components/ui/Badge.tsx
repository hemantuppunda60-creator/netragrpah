import * as React from 'react'
import { ShieldCheck, Flag } from 'lucide-react'
import { cn } from '../../lib/cn'

export type BadgeVariant = 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'convicted'

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant
}

const variantClasses: Record<BadgeVariant, string> = {
  neutral:   'bg-surface-2 text-text-2 border border-border',
  accent:    'bg-accent-soft text-accent border border-transparent',
  success:   'bg-success-soft text-success border border-transparent',
  warning:   'bg-warning-soft text-warning border border-warning/30',
  danger:    'bg-danger-soft text-danger border border-transparent',
  convicted: 'bg-[#912018] text-white border border-transparent',
}

export function Badge({ className, variant = 'neutral', children, ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex h-[22px] items-center gap-1 rounded-pill px-2.5 text-2xs font-medium leading-none whitespace-nowrap',
        variantClasses[variant],
        className,
      )}
      {...props}
    >
      {children}
    </span>
  )
}

export type PersonStatus = 'recorded' | 'suspect' | 'accused' | 'convicted'

export function StatusBadge({
  status,
  label,
}: {
  status: PersonStatus | string
  label?: string
}) {
  const map: Record<string, { variant: BadgeVariant; text: string }> = {
    recorded:            { variant: 'neutral', text: 'Recorded' },
    suspect:             { variant: 'warning', text: 'Suspect' },
    accused:             { variant: 'danger', text: 'Accused' },
    convicted:           { variant: 'convicted', text: 'Convicted' },
    open:                { variant: 'accent', text: 'Open' },
    under_investigation: { variant: 'warning', text: 'Under investigation' },
    chargesheeted:       { variant: 'neutral', text: 'Chargesheeted' },
    closed:              { variant: 'success', text: 'Closed' },
    pending:             { variant: 'neutral', text: 'Pending' },
    processing:          { variant: 'accent', text: 'Processing' },
    done:                { variant: 'success', text: 'Done' },
    failed:              { variant: 'danger', text: 'Failed' },
    skipped:             { variant: 'neutral', text: 'Skipped' },
  }

  const info = map[status] ?? { variant: 'neutral' as BadgeVariant, text: status }
  return (
    <Badge variant={info.variant}>
      {status === 'convicted' && <ShieldCheck className="h-3 w-3" aria-hidden="true" />}
      <span>{label ?? info.text}</span>
    </Badge>
  )
}

export function RiskBadge({
  level,
  label,
}: {
  level: 'low' | 'medium' | 'high' | 'flagged'
  label?: string
}) {
  const map: Record<string, { variant: BadgeVariant; text: string }> = {
    low:     { variant: 'neutral', text: 'Low' },
    medium:  { variant: 'warning', text: 'Medium' },
    high:    { variant: 'danger', text: 'High' },
    flagged: { variant: 'danger', text: 'Flagged' },
  }
  const info = map[level]
  return (
    <Badge variant={info.variant}>
      {level === 'flagged' && <Flag className="h-3 w-3" aria-hidden="true" />}
      <span>{label ?? info.text}</span>
    </Badge>
  )
}
