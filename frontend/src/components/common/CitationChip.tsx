import { FileText, Lock } from 'lucide-react'
import { cn } from '../../lib/cn'

export interface CitationChipProps {
  label: string
  unavailable?: boolean
  onClick?: () => void
  className?: string
}

export function CitationChip({ label, unavailable = false, onClick, className }: CitationChipProps) {
  return (
    <button
      type="button"
      disabled={unavailable}
      onClick={onClick}
      title={unavailable ? 'Restricted: not in your scope' : label}
      className={cn(
        'inline-flex items-center gap-1.5 rounded-pill border px-2.5 py-0.5 text-2xs font-medium transition-colors',
        unavailable
          ? 'cursor-not-allowed border-border bg-surface-2 text-text-3'
          : 'border-border-strong bg-surface text-text hover:bg-accent-soft hover:text-accent',
        className,
      )}
    >
      {unavailable ? (
        <Lock className="h-3 w-3" aria-hidden="true" />
      ) : (
        <FileText className="h-3 w-3" aria-hidden="true" />
      )}
      <span>{label}</span>
    </button>
  )
}
