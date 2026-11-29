import * as React from 'react'
import { useTranslation } from 'react-i18next'
import { useAuthStore } from '../../store/auth'
import { Dialog } from '../ui/Dialog'
import { Button } from '../ui/Button'

export function IdleGuard() {
  const { t } = useTranslation()
  const { user, settings, logout } = useAuthStore()
  const timeoutMinutes = settings.idle_timeout_minutes ?? 15
  const warnBeforeSeconds = 60

  const [secondsLeft, setSecondsLeft] = React.useState<number | null>(null)
  const lastActivityRef = React.useRef<number>(Date.now())

  React.useEffect(() => {
    if (!user) return

    const reset = () => {
      lastActivityRef.current = Date.now()
      setSecondsLeft((prev) => (prev !== null ? null : prev))
    }

    const events = ['mousemove', 'keydown', 'touchstart', 'click'] as const
    events.forEach((ev) => window.addEventListener(ev, reset, { passive: true }))

    const interval = window.setInterval(() => {
      const elapsedSec = Math.floor((Date.now() - lastActivityRef.current) / 1000)
      const totalSec = timeoutMinutes * 60
      const remaining = totalSec - elapsedSec

      if (remaining <= 0) {
        setSecondsLeft(null)
        void logout()
      } else if (remaining <= warnBeforeSeconds) {
        setSecondsLeft(remaining)
      }
    }, 1000)

    return () => {
      events.forEach((ev) => window.removeEventListener(ev, reset))
      window.clearInterval(interval)
    }
  }, [user, timeoutMinutes, logout])

  if (!user || secondsLeft === null) return null

  return (
    <Dialog
      open
      onClose={() => {
        lastActivityRef.current = Date.now()
        setSecondsLeft(null)
      }}
      title={t('auth.session_expiring')}
      description={t('auth.session_expiring_body', { seconds: secondsLeft })}
      footer={
        <>
          <Button variant="secondary" onClick={() => void logout()}>
            {t('auth.logout')}
          </Button>
          <Button
            variant="primary"
            onClick={() => {
              lastActivityRef.current = Date.now()
              setSecondsLeft(null)
            }}
          >
            {t('auth.stay_signed_in')}
          </Button>
        </>
      }
    >
      <div />
    </Dialog>
  )
}
