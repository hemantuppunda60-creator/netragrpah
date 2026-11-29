import * as React from 'react'
import { AlertCircle } from 'lucide-react'
import { cn } from '../../lib/cn'

export interface FieldWrapperProps {
  id: string
  label?: string
  helper?: string
  error?: string
  required?: boolean
  children: React.ReactNode
  className?: string
}

export function FieldWrapper({
  id,
  label,
  helper,
  error,
  required,
  children,
  className,
}: FieldWrapperProps) {
  return (
    <div className={cn('flex flex-col gap-1.5', className)}>
      {label && (
        <label htmlFor={id} className="text-xs font-medium text-text-2">
          {label}
          {required && (
            <span className="ml-0.5 text-danger" aria-hidden="true">
              *
            </span>
          )}
        </label>
      )}
      {children}
      {error ? (
        <p id={`${id}-error`} role="alert" className="flex items-center gap-1 text-2xs text-danger">
          <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </p>
      ) : helper ? (
        <p id={`${id}-helper`} className="text-2xs text-text-2">
          {helper}
        </p>
      ) : null}
    </div>
  )
}

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string
  helper?: string
  error?: string
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ id, label, helper, error, required, className, ...props }, ref) => {
    const generatedId = React.useId()
    const inputId = id ?? generatedId
    const describedBy = error
      ? `${inputId}-error`
      : helper
        ? `${inputId}-helper`
        : undefined

    return (
      <FieldWrapper id={inputId} label={label} helper={helper} error={error} required={required}>
        <input
          ref={ref}
          id={inputId}
          required={required}
          aria-required={required || undefined}
          aria-invalid={Boolean(error) || undefined}
          aria-describedby={describedBy}
          className={cn(
            'h-9 w-full rounded-sm border bg-surface px-3 text-sm text-text placeholder:text-text-3',
            'transition-colors duration-150',
            error
              ? 'border-danger focus:border-danger focus:ring-danger'
              : 'border-border-strong focus:border-accent focus:ring-1 focus:ring-accent',
            'disabled:cursor-not-allowed disabled:bg-surface-2 disabled:opacity-60',
            className,
          )}
          {...props}
        />
      </FieldWrapper>
    )
  },
)
Input.displayName = 'Input'

export interface TextareaProps extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string
  helper?: string
  error?: string
}

export const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(
  ({ id, label, helper, error, required, className, rows = 3, ...props }, ref) => {
    const generatedId = React.useId()
    const inputId = id ?? generatedId
    const describedBy = error
      ? `${inputId}-error`
      : helper
        ? `${inputId}-helper`
        : undefined

    return (
      <FieldWrapper id={inputId} label={label} helper={helper} error={error} required={required}>
        <textarea
          ref={ref}
          id={inputId}
          rows={rows}
          required={required}
          aria-required={required || undefined}
          aria-invalid={Boolean(error) || undefined}
          aria-describedby={describedBy}
          className={cn(
            'w-full rounded-sm border bg-surface px-3 py-2 text-sm text-text placeholder:text-text-3',
            'transition-colors duration-150',
            error
              ? 'border-danger focus:border-danger focus:ring-danger'
              : 'border-border-strong focus:border-accent focus:ring-1 focus:ring-accent',
            'disabled:cursor-not-allowed disabled:bg-surface-2 disabled:opacity-60',
            className,
          )}
          {...props}
        />
      </FieldWrapper>
    )
  },
)
Textarea.displayName = 'Textarea'
