import * as React from 'react'
import { Check, ChevronDown } from 'lucide-react'
import { cn } from '../../lib/cn'
import { FieldWrapper } from './Input'

export interface SelectOption {
  value: string
  label: string
}

export interface SelectProps extends Omit<React.SelectHTMLAttributes<HTMLSelectElement>, 'children'> {
  label?: string
  helper?: string
  error?: string
  options: SelectOption[]
  placeholder?: string
}

export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
  ({ id, label, helper, error, required, options, placeholder, className, ...props }, ref) => {
    const generatedId = React.useId()
    const inputId = id ?? generatedId

    return (
      <FieldWrapper id={inputId} label={label} helper={helper} error={error} required={required}>
        <div className="relative">
          <select
            ref={ref}
            id={inputId}
            required={required}
            aria-required={required || undefined}
            aria-invalid={Boolean(error) || undefined}
            className={cn(
              'h-9 w-full appearance-none rounded-sm border bg-surface pl-3 pr-8 text-sm text-text',
              error
                ? 'border-danger focus:border-danger'
                : 'border-border-strong focus:border-accent focus:ring-1 focus:ring-accent',
              'disabled:cursor-not-allowed disabled:bg-surface-2 disabled:opacity-60',
              className,
            )}
            {...props}
          >
            {placeholder && <option value="">{placeholder}</option>}
            {options.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          <ChevronDown
            className="pointer-events-none absolute right-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-text-3"
            aria-hidden="true"
          />
        </div>
      </FieldWrapper>
    )
  },
)
Select.displayName = 'Select'

export interface ComboboxProps {
  id?: string
  label?: string
  helper?: string
  error?: string
  required?: boolean
  options: SelectOption[]
  value: string
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
}

export function Combobox({
  id,
  label,
  helper,
  error,
  required,
  options,
  value,
  onChange,
  placeholder = 'Search…',
  disabled,
}: ComboboxProps) {
  const generatedId = React.useId()
  const inputId = id ?? generatedId
  const [open, setOpen] = React.useState(false)
  const [query, setQuery] = React.useState('')
  const containerRef = React.useRef<HTMLDivElement>(null)

  const selectedLabel = options.find((o) => o.value === value)?.label ?? ''
  const filtered = options.filter((o) =>
    o.label.toLowerCase().includes(query.toLowerCase()),
  )

  React.useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', onDocClick)
    return () => document.removeEventListener('mousedown', onDocClick)
  }, [])

  return (
    <FieldWrapper id={inputId} label={label} helper={helper} error={error} required={required}>
      <div ref={containerRef} className="relative">
        <input
          id={inputId}
          type="text"
          disabled={disabled}
          role="combobox"
          aria-expanded={open}
          aria-autocomplete="list"
          placeholder={placeholder}
          value={open ? query : selectedLabel}
          onFocus={() => {
            setQuery('')
            setOpen(true)
          }}
          onChange={(e) => {
            setQuery(e.target.value)
            setOpen(true)
          }}
          className={cn(
            'h-9 w-full rounded-sm border bg-surface px-3 pr-8 text-sm text-text placeholder:text-text-3',
            error ? 'border-danger' : 'border-border-strong focus:border-accent',
          )}
        />
        <ChevronDown
          className="pointer-events-none absolute right-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-text-3"
          aria-hidden="true"
        />
        {open && (
          <ul
            role="listbox"
            className="absolute z-30 mt-1 max-h-52 w-full overflow-auto rounded-sm border border-border bg-surface py-1 shadow-pop"
          >
            {filtered.length === 0 ? (
              <li className="px-3 py-2 text-xs text-text-3">No matches</li>
            ) : (
              filtered.map((opt) => (
                <li
                  key={opt.value}
                  role="option"
                  aria-selected={opt.value === value}
                  onMouseDown={(e) => {
                    e.preventDefault()
                    onChange(opt.value)
                    setOpen(false)
                  }}
                  className={cn(
                    'flex cursor-pointer items-center justify-between px-3 py-1.5 text-sm',
                    opt.value === value
                      ? 'bg-accent-soft text-accent'
                      : 'text-text hover:bg-surface-2',
                  )}
                >
                  <span>{opt.label}</span>
                  {opt.value === value && <Check className="h-3.5 w-3.5" aria-hidden="true" />}
                </li>
              ))
            )}
          </ul>
        )}
      </div>
    </FieldWrapper>
  )
}

export interface CheckboxProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, 'type'> {
  label: string
  helper?: string
}

export const Checkbox = React.forwardRef<HTMLInputElement, CheckboxProps>(
  ({ id, label, helper, className, ...props }, ref) => {
    const generatedId = React.useId()
    const inputId = id ?? generatedId
    return (
      <div className={cn('flex items-start gap-2', className)}>
        <input
          ref={ref}
          id={inputId}
          type="checkbox"
          className="mt-0.5 h-4 w-4 rounded border-border-strong text-accent focus:ring-accent"
          {...props}
        />
        <div className="flex flex-col">
          <label htmlFor={inputId} className="text-sm text-text">
            {label}
          </label>
          {helper && <span className="text-2xs text-text-2">{helper}</span>}
        </div>
      </div>
    )
  },
)
Checkbox.displayName = 'Checkbox'

export interface SwitchProps {
  id?: string
  label: string
  checked: boolean
  onChange: (checked: boolean) => void
  disabled?: boolean
}

export function Switch({ id, label, checked, onChange, disabled }: SwitchProps) {
  const generatedId = React.useId()
  const inputId = id ?? generatedId
  return (
    <div className="flex items-center gap-2.5">
      <button
        id={inputId}
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={cn(
          'relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-pill border-2 border-transparent transition-colors duration-150',
          checked ? 'bg-accent' : 'bg-border-strong',
          disabled && 'cursor-not-allowed opacity-50',
        )}
      >
        <span
          className={cn(
            'pointer-events-none inline-block h-4 w-4 transform rounded-pill bg-white shadow-sm transition-transform duration-150',
            checked ? 'translate-x-4' : 'translate-x-0',
          )}
        />
      </button>
      <label htmlFor={inputId} className="text-sm text-text cursor-pointer">
        {label}
      </label>
    </div>
  )
}

export interface RadioGroupProps {
  name: string
  label?: string
  options: SelectOption[]
  value: string
  onChange: (value: string) => void
  error?: string
}

export function RadioGroup({ name, label, options, value, onChange, error }: RadioGroupProps) {
  const id = React.useId()
  return (
    <FieldWrapper id={id} label={label} error={error}>
      <div role="radiogroup" className="flex flex-col gap-2">
        {options.map((opt) => (
          <label key={opt.value} className="flex items-center gap-2 text-sm text-text cursor-pointer">
            <input
              type="radio"
              name={name}
              value={opt.value}
              checked={value === opt.value}
              onChange={() => onChange(opt.value)}
              className="h-4 w-4 border-border-strong text-accent focus:ring-accent"
            />
            <span>{opt.label}</span>
          </label>
        ))}
      </div>
    </FieldWrapper>
  )
}

export interface DatePickerProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, 'type'> {
  label?: string
  helper?: string
  error?: string
}

export const DatePicker = React.forwardRef<HTMLInputElement, DatePickerProps>(
  ({ id, label, helper, error, required, className, ...props }, ref) => {
    const generatedId = React.useId()
    const inputId = id ?? generatedId
    return (
      <FieldWrapper id={inputId} label={label} helper={helper} error={error} required={required}>
        <input
          ref={ref}
          id={inputId}
          type="date"
          required={required}
          aria-required={required || undefined}
          aria-invalid={Boolean(error) || undefined}
          className={cn(
            'h-9 w-full rounded-sm border bg-surface px-3 text-sm text-text',
            error ? 'border-danger' : 'border-border-strong focus:border-accent',
            className,
          )}
          {...props}
        />
      </FieldWrapper>
    )
  },
)
DatePicker.displayName = 'DatePicker'
