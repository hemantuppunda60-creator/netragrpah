import * as React from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useAuthStore } from '../../store/auth'
import { HttpError } from '../../api/client'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { Card } from '../../components/ui/Card'
import { Banner } from '../../components/common/Banner'
import { ThemeToggle } from '../../components/layout/ThemeToggle'

export function LoginPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { login, verifyMfa, settings, user, needsSetup } = useAuthStore()

  const [branchCode, setBranchCode] = React.useState('')
  const [officerId, setOfficerId] = React.useState('')
  const [password, setPassword] = React.useState('')

  const [mfaToken, setMfaToken] = React.useState<string | null>(null)
  const [mfaCode, setMfaCode] = React.useState('')

  const [loading, setLoading] = React.useState(false)
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (needsSetup === true) {
      navigate('/setup', { replace: true })
    } else if (user) {
      const next = searchParams.get('next') || '/'
      navigate(next, { replace: true })
    }
  }, [user, needsSetup, navigate, searchParams])

  const handleLoginSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErrorMsg(null)
    setLoading(true)
    try {
      const res = await login({
        branch_code: branchCode.trim() || undefined,
        officer_id: officerId.trim(),
        password,
      })
      if (res.mfa_required && res.mfa_token) {
        setMfaToken(res.mfa_token)
      } else {
        const next = searchParams.get('next') || '/'
        navigate(next, { replace: true })
      }
    } catch (err) {
      if (err instanceof HttpError) {
        if (err.code === 'AUTH_LOCKED') {
          const mins = (err.details.minutes_remaining as number) ?? 15
          setErrorMsg(t('auth.locked', { minutes: mins }))
        } else if (err.code === 'RATE_LIMITED') {
          setErrorMsg(t('auth.rate_limited'))
        } else {
          setErrorMsg(t('auth.invalid_credentials'))
        }
      } else {
        setErrorMsg(t('error'))
      }
    } finally {
      setLoading(false)
    }
  }

  const handleMfaSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!mfaToken) return
    setErrorMsg(null)
    setLoading(true)
    try {
      await verifyMfa(mfaToken, mfaCode.trim())
      const next = searchParams.get('next') || '/'
      navigate(next, { replace: true })
    } catch {
      setErrorMsg('Invalid one-time code. Please try again.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-bg text-text flex flex-col justify-between p-6">
      <div className="flex justify-end">
        <ThemeToggle />
      </div>

      <main className="mx-auto w-full max-w-[400px]">
        <Card padding="lg">
          <div className="mb-6 flex flex-col items-center text-center">
            <svg width="40" height="40" viewBox="0 0 64 64" fill="none" aria-hidden="true">
              <circle cx="32" cy="32" r="28" stroke="var(--accent)" strokeWidth="3.5" />
              <circle cx="32" cy="18" r="5" fill="var(--accent)" />
              <circle cx="18" cy="44" r="5" fill="var(--accent)" />
              <circle cx="46" cy="44" r="5" fill="var(--accent)" />
              <line x1="32" y1="23" x2="18" y2="39" stroke="var(--accent)" strokeWidth="2.5" />
              <line x1="32" y1="23" x2="46" y2="39" stroke="var(--accent)" strokeWidth="2.5" />
              <line x1="23" y1="44" x2="41" y2="44" stroke="var(--accent)" strokeWidth="2.5" />
            </svg>
            <h1 className="mt-3 text-lg font-semibold text-text">{t('app_name')}</h1>
            {settings.org_name && (
              <p className="mt-0.5 text-xs font-medium text-text-2">{settings.org_name}</p>
            )}
            <p className="mt-1 text-xs text-text-3">
              {mfaToken ? t('auth.mfa_subtitle') : t('auth.login_subtitle')}
            </p>
          </div>

          {errorMsg && <Banner variant="danger" title={errorMsg} className="mb-4" />}

          {!mfaToken ? (
            <form onSubmit={(e) => void handleLoginSubmit(e)} className="space-y-4">
              <Input
                label={t('auth.branch_code')}
                helper={t('auth.branch_code_hint')}
                value={branchCode}
                onChange={(e) => setBranchCode(e.target.value)}
                autoComplete="organization"
              />
              <Input
                label={t('auth.officer_id')}
                required
                value={officerId}
                onChange={(e) => setOfficerId(e.target.value)}
                autoComplete="username"
              />
              <Input
                label={t('auth.password')}
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
              />
              <Button type="submit" className="w-full" loading={loading}>
                {t('auth.login')}
              </Button>
            </form>
          ) : (
            <form onSubmit={(e) => void handleMfaSubmit(e)} className="space-y-4">
              <Input
                label={t('auth.mfa_code')}
                required
                inputMode="numeric"
                maxLength={6}
                value={mfaCode}
                onChange={(e) => setMfaCode(e.target.value)}
                placeholder="123456"
              />
              <Button type="submit" className="w-full" loading={loading}>
                {t('auth.mfa_verify')}
              </Button>
              <Button
                type="button"
                variant="ghost"
                className="w-full"
                onClick={() => {
                  setMfaToken(null)
                  setMfaCode('')
                  setErrorMsg(null)
                }}
              >
                {t('auth.mfa_back')}
              </Button>
            </form>
          )}
        </Card>

        {settings.login_notice && (
          <p className="mt-4 text-center text-2xs text-text-3">{settings.login_notice}</p>
        )}
      </main>

      <footer className="text-center text-2xs text-text-3">
        {t('app_name')} · {t('app_tagline')}
      </footer>
    </div>
  )
}
