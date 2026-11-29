import { Link } from 'react-router-dom'
import { FileQuestion } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Card } from '../components/ui/Card'
import { Button } from '../components/ui/Button'

export function NotFoundPage() {
  const { t } = useTranslation()
  return (
    <div className="flex min-h-[60vh] items-center justify-center p-6">
      <Card padding="lg" className="max-w-md text-center">
        <FileQuestion className="mx-auto h-10 w-10 text-text-3 stroke-[1.5]" aria-hidden="true" />
        <h1 className="mt-3 text-lg font-semibold text-text">{t('not_found.title')}</h1>
        <p className="mt-1 text-sm text-text-2">{t('not_found.description')}</p>
        <Link to="/" className="mt-5 inline-block">
          <Button variant="primary" size="sm">
            {t('not_found.back')}
          </Button>
        </Link>
      </Card>
    </div>
  )
}
