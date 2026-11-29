import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { CheckCircle2 } from 'lucide-react'
import { api, HttpError } from '../../api/client'
import type { LoginResponse } from '../../api/types'
import { useAuthStore } from '../../store/auth'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { Select } from '../../components/ui/Select'
import { Card } from '../../components/ui/Card'
import { Banner } from '../../components/common/Banner'
import { Stepper } from '../../components/common/Stepper'
import { ThemeToggle } from '../../components/layout/ThemeToggle'

const TIMEZONES = [
  { value: 'Asia/Kolkata', label: 'Asia/Kolkata (IST)' },
  { value: 'UTC', label: 'UTC' },
  { value: 'Asia/Singapore', label: 'Asia/Singapore' },
  { value: 'Europe/London', label: 'Europe/London' },
  { value: 'America/New_York', label: 'America/New_York' },
]

function passwordStrength(pw: string): { score: number; label: string } {
  let score = 0
  if (pw.length >= 12) score++
  if (/[a-z]/.test(pw)) score++
  if (/[A-Z]/.test(pw)) score++
  if (/\d/.test(pw)) score++
  if (/[^A-Za-z0-9]/.test(pw)) score++
  if (score <= 2) return { score, label: 'Weak' }
  if (score <= 4) return { score, label: 'Fair' }
  return { score, label: 'Strong' }
}

export function SetupWizard() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { needsSetup, setAuth } = useAuthStore()

  const [step, setStep] = React.useState(0)
  const [setupToken, setSetupToken] = React.useState('')
  const [orgName, setOrgName] = React.useState('')
  const [timezone, setTimezone] = React.useState('Asia/Kolkata')
  const [fullName, setFullName] = React.useState('')
  const [officerId, setOfficerId] = React.useState('')
  const [email, setEmail] = React.useState('')
  const [password, setPassword] = React.useState('')
  const [confirmPassword, setConfirmPassword] = React.useState('')

  const [loading, setLoading] = React.useState(false)
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (needsSetup === false && step < 3) {
      navigate('/login', { replace: true })
    }
  }, [needsSetup, step, navigate])

  const steps = [
    { key: 'token', label: t('setup.step_token') },
    { key: 'org', label: t('setup.step_org') },
    { key: 'admin', label: t('setup.step_admin') },
    { key: 'done', label: t('setup.step_done') },
  ]

  const strength = passwordStrength(password)

  const handleNext = () => {
    setErrorMsg(null)
    if (step === 0 && !setupToken.trim()) {
      setErrorMsg('Please enter the setup token from the backend logs.')
      return
    }
    if (step === 1 && !orgName.trim()) {
      setErrorMsg('Please enter your organisation name.')
      return
    }
    setStep((s) => s + 1)
  }

  const handleComplete = async (e: React.FormEvent) => {
    e.preventDefault()
    setErrorMsg(null)
    if (password.length < 12) {
      setErrorMsg('Password must be at least 12 characters.')
      return
    }
    if (password !== confirmPassword) {
      setErrorMsg('Passwords do not match.')
      return
    }
    setLoading(true)
    try {
      const res = await api.post<LoginResponse>(
        '/setup/complete',
        {
          setup_token: setupToken.trim(),
          org_name: orgName.trim(),
          full_name: fullName.trim(),
          officer_id: officerId.trim(),
          email: email.trim(),
          password,
          timezone,
        },
        { skipAuth: true },
      )
      if (res.access_token && res.user) {
        setAuth(res.access_token, res.user, res.user.permissions ?? [], {
          org_name: orgName.trim(),
          default_timezone: timezone,
        })
      }
      setStep(3)
    } catch (err) {
      if (err instanceof HttpError) {
        setErrorMsg(err.message)
      } else {
        setErrorMsg(t('error'))
      }
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-bg text-text flex flex-col justify-between p-6">
      <div className="flex justify-end">
        <ThemeToggle />
      </div>

      <main className="mx-auto w-full max-w-xl">
        <Card padding="lg">
          <div className="mb-6">
            <h1 className="text-lg font-semibold text-text">{t('setup.title')}</h1>
            <p className="mt-1 text-sm text-text-2">{t('setup.description')}</p>
          </div>

          <Stepper steps={steps} currentIndex={step} className="mb-6" />

          {errorMsg && <Banner variant="danger" title={errorMsg} className="mb-4" />}

          {step === 0 && (
            <div className="space-y-4">
              <Input
                label={t('setup.setup_token')}
                helper={t('setup.setup_token_hint')}
                required
                value={setupToken}
                onChange={(e) => setSetupToken(e.target.value)}
                className="font-mono"
              />
              <div className="flex justify-end">
                <Button onClick={handleNext}>{t('setup.next')}</Button>
              </div>
            </div>
          )}

          {step === 1 && (
            <div className="space-y-4">
              <Input
                label={t('setup.org_name')}
                required
                value={orgName}
                onChange={(e) => setOrgName(e.target.value)}
                placeholder="State Crime Intelligence Bureau"
              />
              <Select
                label={t('setup.timezone')}
                options={TIMEZONES}
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
              />
              <div className="flex justify-between">
                <Button variant="secondary" onClick={() => setStep(0)}>
                  {t('setup.back')}
                </Button>
                <Button onClick={handleNext}>{t('setup.next')}</Button>
              </div>
            </div>
          )}

          {step === 2 && (
            <form onSubmit={(e) => void handleComplete(e)} className="space-y-4">
              <Input
                label={t('setup.admin_name')}
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
              <Input
                label={t('setup.officer_id')}
                required
                value={officerId}
                onChange={(e) => setOfficerId(e.target.value)}
              />
              <Input
                label={t('setup.email')}
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
              <div>
                <Input
                  label={t('setup.password')}
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  helper="At least 12 characters with mixed case, digits, and symbols."
                />
                {password && (
                  <p className="mt-1 text-2xs text-text-2">
                    Strength: <span className="font-medium">{strength.label}</span>
                  </p>
                )}
              </div>
              <Input
                label={t('setup.confirm_password')}
                type="password"
                required
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
              />
              <div className="flex justify-between pt-2">
                <Button type="button" variant="secondary" onClick={() => setStep(1)}>
                  {t('setup.back')}
                </Button>
                <Button type="submit" loading={loading}>
                  {t('setup.submit')}
                </Button>
              </div>
            </form>
          )}

          {step === 3 && (
            <div className="space-y-4">
              <div className="flex items-center gap-2 text-success">
                <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
                <h2 className="text-md font-semibold text-text">{t('setup.done_title')}</h2>
              </div>
              <p className="text-sm text-text-2">{t('setup.done_description')}</p>
              <ol className="list-decimal pl-5 space-y-1.5 text-sm text-text">
                <li>{t('setup.done_step_1')}</li>
                <li>{t('setup.done_step_2')}</li>
                <li>{t('setup.done_step_3')}</li>
                <li>{t('setup.done_step_4')}</li>
              </ol>
              <div className="flex justify-end pt-2">
                <Button onClick={() => navigate('/', { replace: true })}>
                  {t('setup.go_to_dashboard')}
                </Button>
              </div>
            </div>
          )}
        </Card>
      </main>

      <footer className="text-center text-2xs text-text-3">
        {t('app_name')} · {t('app_tagline')}
      </footer>
    </div>
  )
}
