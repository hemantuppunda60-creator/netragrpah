import type { Config } from 'tailwindcss'
import forms from '@tailwindcss/forms'
import typography from '@tailwindcss/typography'

const config: Config = {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      fontFamily: {
        sans:  ['InterVariable', 'Inter', 'system-ui', 'sans-serif'],
        mono:  ['JetBrains Mono', 'ui-monospace', 'monospace'],
      },
      colors: {
        // Map CSS variables from tokens.css so Tailwind classes work
        bg:           'var(--bg)',
        surface:      'var(--surface)',
        'surface-2':  'var(--surface-2)',
        border:       'var(--border)',
        'border-strong': 'var(--border-strong)',
        text:         'var(--text)',
        'text-2':     'var(--text-2)',
        'text-3':     'var(--text-3)',
        accent:       'var(--accent)',
        'accent-hover': 'var(--accent-hover)',
        'accent-soft':  'var(--accent-soft)',
        'on-accent':    'var(--on-accent)',
        success:        'var(--success)',
        'success-soft': 'var(--success-soft)',
        warning:        'var(--warning)',
        'warning-soft': 'var(--warning-soft)',
        danger:         'var(--danger)',
        'danger-soft':  'var(--danger-soft)',
      },
      borderRadius: {
        sm:   'var(--radius-sm)',
        DEFAULT: 'var(--radius-sm)',
        md:   'var(--radius-md)',
        pill: 'var(--radius-pill)',
      },
      boxShadow: {
        sm:  'var(--shadow-sm)',
        pop: 'var(--shadow-pop)',
      },
      fontSize: {
        '2xs': ['0.75rem', { lineHeight: '1rem' }],     // 12 captions
        xs:    ['0.8125rem', { lineHeight: '1.25rem' }], // 13 dense
        sm:    ['0.875rem', { lineHeight: '1.25rem' }],  // 14 base
        md:    ['1rem', { lineHeight: '1.5rem' }],       // 16 card titles
        lg:    ['1.25rem', { lineHeight: '1.75rem' }],   // 20 page titles
        xl:    ['1.5rem', { lineHeight: '2rem' }],       // 24 dashboard numbers
        '2xl': ['1.875rem', { lineHeight: '2.25rem' }],  // 30 empty/login
      },
      animation: {
        'fade-in':  'fade-in 0.15s ease-out',
        'slide-up': 'slide-up 0.2s ease-out',
        shimmer:    'shimmer 1.5s infinite',
      },
      keyframes: {
        'fade-in': {
          '0%':   { opacity: '0' },
          '100%': { opacity: '1' },
        },
        'slide-up': {
          '0%':   { opacity: '0', transform: 'translateY(8px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        shimmer: {
          '0%':   { backgroundPosition: '-200% 0' },
          '100%': { backgroundPosition: '200% 0' },
        },
      },
    },
  },
  plugins: [forms, typography],
}

export default config
