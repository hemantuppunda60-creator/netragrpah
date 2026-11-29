import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { ThemePreference } from '../api/types'

interface ThemeState {
  theme: ThemePreference
  setTheme: (theme: ThemePreference) => void
  resolvedTheme: () => 'light' | 'dark'
}

export function applyThemeToDocument(theme: ThemePreference): void {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  const prefersDark =
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-color-scheme: dark)').matches

  const isDark = theme === 'dark' || (theme === 'system' && prefersDark)
  if (isDark) {
    root.classList.add('dark')
  } else {
    root.classList.remove('dark')
  }
}

export const useThemeStore = create<ThemeState>()(
  persist(
    (set, get) => ({
      theme: 'system',
      setTheme: (theme) => {
        applyThemeToDocument(theme)
        set({ theme })
      },
      resolvedTheme: () => {
        const t = get().theme
        if (t === 'light' || t === 'dark') return t
        if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
          return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
        }
        return 'light'
      },
    }),
    {
      name: 'netragraph-theme',
      onRehydrateStorage: () => (state) => {
        if (state) applyThemeToDocument(state.theme)
      },
    },
  ),
)
