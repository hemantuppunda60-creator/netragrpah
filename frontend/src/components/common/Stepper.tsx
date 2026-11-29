import { Check } from 'lucide-react'
import { cn } from '../../lib/cn'

export interface StepItem {
  key: string
  label: string
}

export interface StepperProps {
  steps: StepItem[]
  currentIndex: number
  className?: string
}

export function Stepper({ steps, currentIndex, className }: StepperProps) {
  return (
    <nav aria-label="Progress" className={cn('w-full', className)}>
      <ol className="flex items-center justify-between gap-2">
        {steps.map((step, idx) => {
          const isDone = idx < currentIndex
          const isCurrent = idx === currentIndex
          return (
            <li key={step.key} className="flex flex-1 items-center gap-2">
              <div
                aria-current={isCurrent ? 'step' : undefined}
                className={cn(
                  'flex h-7 w-7 shrink-0 items-center justify-center rounded-pill text-xs font-semibold',
                  isDone && 'bg-success text-white',
                  isCurrent && 'bg-accent text-on-accent',
                  !isDone && !isCurrent && 'border border-border-strong bg-surface text-text-3',
                )}
              >
                {isDone ? <Check className="h-4 w-4" aria-hidden="true" /> : idx + 1}
              </div>
              <span
                className={cn(
                  'text-xs font-medium hidden sm:inline',
                  isCurrent ? 'text-text' : isDone ? 'text-text-2' : 'text-text-3',
                )}
              >
                {step.label}
              </span>
              {idx < steps.length - 1 && (
                <div
                  className={cn(
                    'h-px flex-1',
                    isDone ? 'bg-success' : 'bg-border',
                  )}
                  aria-hidden="true"
                />
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
