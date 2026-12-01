import * as React from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, Trash2 } from 'lucide-react'
import { api, HttpError } from '../../api/client'
import { usePublicConfig } from '../../hooks/usePublicConfig'
import { Drawer, Dialog } from '../../components/ui/Dialog'
import { Button } from '../../components/ui/Button'
import { Input, Textarea } from '../../components/ui/Input'
import { Select, Checkbox } from '../../components/ui/Select'
import { Badge } from '../../components/ui/Badge'
import { toast } from '../../store/toast'

interface DuplicateMatch {
  person: { id: string; person_code: string; full_name: string }
  score: number
  reasons: { kind: string; value: unknown }[]
}

const IDENT_KINDS = [
  { value: 'phone', label: 'Phone' },
  { value: 'vehicle', label: 'Vehicle' },
  { value: 'bank_account', label: 'Bank Account / UPI' },
  { value: 'email', label: 'Email' },
  { value: 'id_document', label: 'ID Document' },
]

export function PersonDrawer({
  open,
  onClose,
}: {
  open: boolean
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const { data: pubConfig } = usePublicConfig()

  const [fullName, setFullName] = React.useState('')
  const [aliasesText, setAliasesText] = React.useState('')
  const [gender, setGender] = React.useState('')
  const [dob, setDob] = React.useState('')
  const [addressText, setAddressText] = React.useState('')
  const [sharingLevel, setSharingLevel] = React.useState('branch')
  const [notes, setNotes] = React.useState('')
  const [identifiers, setIdentifiers] = React.useState<
    { kind: string; value: string; label: string }[]
  >([])
  const [customAttrs, setCustomAttrs] = React.useState<Record<string, unknown>>({})
  const [dupMatches, setDupMatches] = React.useState<DuplicateMatch[] | null>(null)

  const genderOptions = (pubConfig?.option_lists?.gender ?? []).map((o) => ({
    value: o.value,
    label: o.label,
  }))
  const customFields = pubConfig?.custom_fields?.person ?? []

  const createMutation = useMutation({
    mutationFn: (confirmNotDuplicate: boolean) =>
      api.post('/persons', {
        full_name: fullName.trim(),
        aliases: aliasesText
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
        gender: gender || null,
        date_of_birth: dob || null,
        address_text: addressText.trim() || null,
        sharing_level: sharingLevel,
        notes: notes.trim() || null,
        attributes: customAttrs,
        identifiers: identifiers
          .filter((i) => i.value.trim())
          .map((i) => ({ kind: i.kind, value: i.value.trim(), label: i.label.trim() || null })),
        confirm_not_duplicate: confirmNotDuplicate,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['persons'] })
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      setDupMatches(null)
      setFullName('')
      setAliasesText('')
      setGender('')
      setDob('')
      setAddressText('')
      setNotes('')
      setIdentifiers([])
      setCustomAttrs({})
      toast.success('Person added to registry')
      onClose()
    },
    onError: (err) => {
      if (err instanceof HttpError && err.status === 409 && Array.isArray(err.details.matches)) {
        setDupMatches(err.details.matches as DuplicateMatch[])
        return
      }
      toast.error('Could not save person', err instanceof HttpError ? err.message : undefined)
    },
  })

  return (
    <>
      <Drawer
        open={open}
        onClose={onClose}
        title="Add person"
        widthClass="w-[520px]"
        footer={
          <>
            <Button variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button
              loading={createMutation.isPending}
              disabled={!fullName.trim()}
              onClick={() => createMutation.mutate(false)}
            >
              Save person
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Input
            label="Full name"
            required
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
          />
          <Input
            label="Aliases"
            helper="Comma-separated aliases"
            value={aliasesText}
            onChange={(e) => setAliasesText(e.target.value)}
          />
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Select
              label="Gender"
              placeholder="Select…"
              options={genderOptions}
              value={gender}
              onChange={(e) => setGender(e.target.value)}
            />
            <Input
              label="Date of birth"
              type="date"
              value={dob}
              onChange={(e) => setDob(e.target.value)}
            />
          </div>
          <Input
            label="Address"
            value={addressText}
            onChange={(e) => setAddressText(e.target.value)}
          />
          <Select
            label="Sharing level"
            value={sharingLevel}
            onChange={(e) => setSharingLevel(e.target.value)}
            options={[
              { value: 'branch', label: 'Branch only' },
              { value: 'district', label: 'District' },
              { value: 'state', label: 'State' },
            ]}
          />

          {/* Identifiers */}
          <div className="space-y-2 border-t border-border pt-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-text-2">Identifiers</span>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() =>
                  setIdentifiers([...identifiers, { kind: 'phone', value: '', label: '' }])
                }
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Add identifier</span>
              </Button>
            </div>
            {identifiers.map((ident, idx) => (
              <div key={idx} className="grid grid-cols-12 items-end gap-2">
                <div className="col-span-4">
                  <Select
                    aria-label="Identifier kind"
                    options={IDENT_KINDS}
                    value={ident.kind}
                    onChange={(e) => {
                      const next = [...identifiers]
                      next[idx] = { ...ident, kind: e.target.value }
                      setIdentifiers(next)
                    }}
                  />
                </div>
                <div className="col-span-7">
                  <Input
                    aria-label="Identifier value"
                    placeholder="Value…"
                    value={ident.value}
                    onChange={(e) => {
                      const next = [...identifiers]
                      next[idx] = { ...ident, value: e.target.value }
                      setIdentifiers(next)
                    }}
                  />
                </div>
                <div className="col-span-1">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    aria-label="Remove identifier"
                    onClick={() => setIdentifiers(identifiers.filter((_, i) => i !== idx))}
                  >
                    <Trash2 className="h-3.5 w-3.5 text-danger" aria-hidden="true" />
                  </Button>
                </div>
              </div>
            ))}
          </div>

          {/* Dynamic custom fields */}
          {customFields.length > 0 && (
            <div className="space-y-3 border-t border-border pt-3">
              <p className="text-xs font-medium text-text-2">Custom fields</p>
              {customFields.map((cf) => {
                const val = customAttrs[cf.key]
                if (cf.field_type === 'boolean') {
                  return (
                    <Checkbox
                      key={cf.id}
                      label={cf.label}
                      checked={Boolean(val)}
                      onChange={(e) =>
                        setCustomAttrs((prev) => ({ ...prev, [cf.key]: e.target.checked }))
                      }
                    />
                  )
                }
                return (
                  <Input
                    key={cf.id}
                    label={cf.label}
                    required={cf.is_required}
                    type={cf.field_type === 'number' ? 'number' : cf.field_type === 'date' ? 'date' : 'text'}
                    value={String(val ?? '')}
                    onChange={(e) =>
                      setCustomAttrs((prev) => ({ ...prev, [cf.key]: e.target.value }))
                    }
                  />
                )
              })}
            </div>
          )}

          <Textarea label="Notes" value={notes} onChange={(e) => setNotes(e.target.value)} />
        </div>
      </Drawer>

      <Dialog
        open={Boolean(dupMatches)}
        onClose={() => setDupMatches(null)}
        title="Possible duplicates found"
        description="Similar records already exist in the registry. Review them before saving."
        footer={
          <>
            <Button variant="secondary" onClick={() => setDupMatches(null)}>
              Cancel
            </Button>
            <Button
              loading={createMutation.isPending}
              onClick={() => createMutation.mutate(true)}
            >
              Save anyway
            </Button>
          </>
        }
      >
        <ul className="divide-y divide-border text-sm">
          {(dupMatches ?? []).map((m) => (
            <li key={m.person.id} className="flex items-center justify-between py-2">
              <div>
                <p className="font-medium text-text">{m.person.full_name}</p>
                <p className="font-mono text-2xs text-text-3">{m.person.person_code}</p>
              </div>
              <div className="flex items-center gap-2">
                <Badge variant="warning">{Math.round(m.score * 100)}% match</Badge>
                <Link
                  to={`/registry/${m.person.person_code}`}
                  className="text-xs font-medium text-accent hover:underline"
                >
                  Open
                </Link>
              </div>
            </li>
          ))}
        </ul>
      </Dialog>
    </>
  )
}
