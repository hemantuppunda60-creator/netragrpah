import { AlertCircle } from 'lucide-react'
import { cn } from '../../lib/cn'
import { Button } from '../ui/Button'

export interface ErrorStateProps {
  message: string
  requestId?: string
  onRetry?: () => void
  className?: string
}

export function ErrorState({ message, requestId, onRetry, className }: ErrorStateProps) {
  return (
    <div
      role="alert"
      className={cn(
        'flex flex-col items-center justify-center rounded-md border border-danger/30 bg-danger-soft/40 px-6 py-10 text-center',
        className,
      )}
    >
      <AlertCircle className="h-9 w-9 text-danger stroke-[1.5]" aria-hidden="true" />
      <p className="mt-3 text-sm font-medium text-text">{message}</p>
      {requestId && (
        <p className="mt-1 font-mono text-2xs text-text-3">Request ID: {requestId}</p>
      )}
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry} className="mt-4">
          Try again
        </Button>
      )}
    </div>
  )
}
