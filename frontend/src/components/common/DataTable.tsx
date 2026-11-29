import * as React from 'react'
import { ArrowDown, ArrowUp, ArrowUpDown, Rows3, Rows4 } from 'lucide-react'
import { cn } from '../../lib/cn'
import { EmptyState } from './EmptyState'
import { TableSkeleton } from './Skeletons'
import { Button } from '../ui/Button'

export interface ColumnDef<T> {
  key: string
  header: string
  sortable?: boolean
  render: (row: T) => React.ReactNode
  className?: string
}

export interface DataTableProps<T> {
  columns: ColumnDef<T>[]
  rows: T[]
  rowKey: (row: T) => string
  loading?: boolean
  total?: number
  page?: number
  pageSize?: number
  onPageChange?: (page: number) => void
  onPageSizeChange?: (pageSize: number) => void
  sortKey?: string
  sortDir?: 'asc' | 'desc'
  onSort?: (key: string) => void
  onRowClick?: (row: T) => void
  selectedKey?: string
  emptyTitle?: string
  emptyDescription?: string
  className?: string
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  loading = false,
  total,
  page = 1,
  pageSize = 25,
  onPageChange,
  onPageSizeChange,
  sortKey,
  sortDir,
  onSort,
  onRowClick,
  selectedKey,
  emptyTitle = 'No data yet',
  emptyDescription = 'Records will appear here once added.',
  className,
}: DataTableProps<T>) {
  const [density, setDensity] = React.useState<'comfortable' | 'compact'>('comfortable')
  const rowPad = density === 'compact' ? 'h-9 py-1.5' : 'h-11 py-2.5'
  const totalCount = total ?? rows.length
  const totalPages = Math.max(1, Math.ceil(totalCount / pageSize))

  if (loading) {
    return (
      <div className={cn('rounded-md border border-border bg-surface shadow-sm', className)}>
        <TableSkeleton rows={5} cols={columns.length} />
      </div>
    )
  }

  if (rows.length === 0) {
    return <EmptyState title={emptyTitle} description={emptyDescription} className={className} />
  }

  return (
    <div className={cn('rounded-md border border-border bg-surface shadow-sm', className)}>
      {/* Toolbar */}
      <div className="flex items-center justify-between border-b border-border px-4 py-2">
        <span className="text-2xs text-text-2 tabular-nums">{totalCount} items</span>
        <button
          type="button"
          aria-label={`Switch to ${density === 'comfortable' ? 'compact' : 'comfortable'} density`}
          onClick={() => setDensity((d) => (d === 'comfortable' ? 'compact' : 'comfortable'))}
          className="inline-flex items-center gap-1 rounded-sm px-2 py-1 text-2xs text-text-2 hover:bg-surface-2 hover:text-text"
        >
          {density === 'comfortable' ? (
            <Rows4 className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <Rows3 className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          <span className="capitalize">{density}</span>
        </button>
      </div>

      {/* Desktop table */}
      <div className="hidden sm:block overflow-x-auto">
        <table className="w-full border-collapse text-left text-xs">
          <thead className="sticky top-0 bg-surface-2 text-text-2">
            <tr className="border-b border-border">
              {columns.map((col) => {
                const isSorted = sortKey === col.key
                return (
                  <th
                    key={col.key}
                    scope="col"
                    className={cn('px-4 py-2.5 font-medium whitespace-nowrap', col.className)}
                  >
                    {col.sortable && onSort ? (
                      <button
                        type="button"
                        onClick={() => onSort(col.key)}
                        className="inline-flex items-center gap-1 hover:text-text"
                      >
                        <span>{col.header}</span>
                        {isSorted ? (
                          sortDir === 'asc' ? (
                            <ArrowUp className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
                          ) : (
                            <ArrowDown className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
                          )
                        ) : (
                          <ArrowUpDown className="h-3.5 w-3.5 opacity-40" aria-hidden="true" />
                        )}
                      </button>
                    ) : (
                      col.header
                    )}
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows.map((row) => {
              const key = rowKey(row)
              const selected = selectedKey === key
              return (
                <tr
                  key={key}
                  tabIndex={onRowClick ? 0 : undefined}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  onKeyDown={
                    onRowClick
                      ? (e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault()
                            onRowClick(row)
                          }
                        }
                      : undefined
                  }
                  className={cn(
                    'transition-colors duration-150',
                    selected ? 'bg-accent-soft' : 'hover:bg-surface-2',
                    onRowClick && 'cursor-pointer',
                  )}
                >
                  {columns.map((col) => (
                    <td key={col.key} className={cn('px-4 text-text', rowPad, col.className)}>
                      {col.render(row)}
                    </td>
                  ))}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {/* Mobile stacked cards (< 640px) */}
      <div className="divide-y divide-border sm:hidden">
        {rows.map((row) => {
          const key = rowKey(row)
          return (
            <div
              key={key}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
              className={cn(
                'space-y-1.5 p-4 text-sm',
                selectedKey === key && 'bg-accent-soft',
                onRowClick && 'cursor-pointer',
              )}
            >
              {columns.map((col) => (
                <div key={col.key} className="flex items-center justify-between gap-3">
                  <span className="text-2xs font-medium text-text-2">{col.header}</span>
                  <span className="text-xs text-text text-right">{col.render(row)}</span>
                </div>
              ))}
            </div>
          )
        })}
      </div>

      {/* Pagination */}
      {(onPageChange || onPageSizeChange) && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-2.5 text-xs text-text-2">
          <div className="flex items-center gap-2">
            <span>Rows per page:</span>
            <select
              aria-label="Rows per page"
              value={pageSize}
              onChange={(e) => onPageSizeChange?.(Number(e.target.value))}
              className="h-7 rounded-sm border border-border-strong bg-surface px-2 text-xs text-text"
            >
              {[10, 25, 50, 100].map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-center gap-2">
            <span className="tabular-nums">
              Page {page} of {totalPages}
            </span>
            <Button
              variant="secondary"
              size="sm"
              disabled={page <= 1}
              onClick={() => onPageChange?.(page - 1)}
            >
              Previous
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={page >= totalPages}
              onClick={() => onPageChange?.(page + 1)}
            >
              Next
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
