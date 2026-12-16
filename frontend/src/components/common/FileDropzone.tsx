import * as React from 'react'
import { Upload, X, FileText } from 'lucide-react'
import { cn } from '../../lib/cn'

export interface FileDropzoneProps {
  accept?: string[]
  maxSizeMb?: number
  files: File[]
  onChange: (files: File[]) => void
  multiple?: boolean
  className?: string
}

export function FileDropzone({
  accept = ['pdf', 'docx', 'txt', 'csv', 'xlsx', 'json', 'jpg', 'jpeg', 'png', 'mp4', 'mov', 'avi', 'mkv', 'webm', 'zip'],
  maxSizeMb = 25,
  files,
  onChange,
  multiple = true,
  className,
}: FileDropzoneProps) {
  const [dragging, setDragging] = React.useState(false)
  const inputRef = React.useRef<HTMLInputElement>(null)

  const handleFiles = (incoming: FileList | null) => {
    if (!incoming) return
    const next = multiple ? [...files, ...Array.from(incoming)] : [incoming[0]]
    onChange(next)
  }

  return (
    <div className={cn('space-y-3', className)}>
      <div
        role="button"
        tabIndex={0}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            inputRef.current?.click()
          }
        }}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragging(false)
          handleFiles(e.dataTransfer.files)
        }}
        className={cn(
          'flex cursor-pointer flex-col items-center justify-center rounded-md border-2 border-dashed px-6 py-8 text-center transition-colors duration-150',
          dragging
            ? 'border-accent bg-accent-soft/50'
            : 'border-border-strong bg-surface hover:bg-surface-2',
        )}
      >
        <Upload className="h-8 w-8 text-text-3 stroke-[1.5]" aria-hidden="true" />
        <p className="mt-2 text-sm font-medium text-text">
          Drop files here or click to browse
        </p>
        <p className="mt-1 text-2xs text-text-2">
          Allowed: {accept.join(', ').toUpperCase()} · Max {maxSizeMb} MB
        </p>
        <input
          ref={inputRef}
          type="file"
          multiple={multiple}
          accept={accept.map((ext) => `.${ext}`).join(',')}
          onChange={(e) => {
            handleFiles(e.target.files)
            e.target.value = ''
          }}
          className="sr-only"
        />
      </div>

      {files.length > 0 && (
        <ul className="divide-y divide-border rounded-md border border-border bg-surface">
          {files.map((file, idx) => (
            <li key={`${file.name}-${idx}`} className="flex items-center justify-between px-3 py-2 text-xs">
              <div className="flex items-center gap-2 truncate">
                <FileText className="h-4 w-4 shrink-0 text-text-3" aria-hidden="true" />
                <span className="truncate font-medium text-text">{file.name}</span>
                <span className="text-text-3 tabular-nums">
                  ({(file.size / 1024).toFixed(1)} KB)
                </span>
              </div>
              <button
                type="button"
                aria-label={`Remove ${file.name}`}
                onClick={() => onChange(files.filter((_, i) => i !== idx))}
                className="rounded-sm p-1 text-text-3 hover:bg-surface-2 hover:text-danger"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
