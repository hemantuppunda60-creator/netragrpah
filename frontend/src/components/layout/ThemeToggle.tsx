import { Monitor, Moon, Sun } from 'lucide-react'
import { useThemeStore } from '../../store/theme'
import type { ThemePreference } from '../../api/types'
import { cn } from '../../lib/cn'

const options: { value: ThemePreference; label: string; icon: typeof Sun }[] = [
  { value: 'light', label: 'Light', icon: Sun },
  { value: 'dark', label: 'Dark', icon: Moon },
  { value: 'system', label: 'System', icon: Monitor },
]

export function ThemeToggle({ className }: { className?: string }) {
  const { theme, setTheme } = useThemeStore()

  return (
    <div
      role="group"
      aria-label="Theme"
      className={cn(
        'inline-flex items-center rounded-sm border border-border bg-surface-2 p-0.5',
        className,
      )}
    >
      {options.map((opt) => {
        const Icon = opt.icon
        const active = theme === opt.value
        return (
          <button
            key={opt.value}
            type="button"
            aria-label={`Use ${opt.label} theme`}
            aria-pressed={active}
            onClick={() => setTheme(opt.value)}
            title={opt.label}
            className={cn(
              'rounded-sm p-1.5 transition-colors duration-150',
              active
                ? 'bg-surface text-accent shadow-sm'
                : 'text-text-3 hover:text-text',
            )}
          >
            <Icon className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        )
      })}
    </div>
  )
}
