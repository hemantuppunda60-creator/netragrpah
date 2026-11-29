import * as React from 'react'
import { Search } from 'lucide-react'
import { Dialog } from '../ui/Dialog'

export function CommandPalette({
  open,
  onClose,
}: {
  open: boolean
  onClose: () => void
}) {
  const [query, setQuery] = React.useState('')

  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        if (open) onClose()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Quick search"
      description="Search people, cases, identifiers, or pages."
    >
      <div className="relative">
        <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-text-3" aria-hidden="true" />
        <input
          type="text"
          autoFocus
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Type to search…"
          className="h-9 w-full rounded-sm border border-border-strong bg-surface pl-9 pr-3 text-sm text-text"
        />
      </div>
      <p className="mt-3 text-xs text-text-3">
        Global search results will appear here once registry and cases are populated.
      </p>
    </Dialog>
  )
}
