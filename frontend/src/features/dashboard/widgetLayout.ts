export interface WidgetLayoutSpec {
  key: string
  size: 'sm' | 'md' | 'lg' | string
  props?: Record<string, unknown>
}

export function sizeToColSpan(size: string): string {
  if (size === 'sm') return 'col-span-12 sm:col-span-6 lg:col-span-3'
  if (size === 'lg') return 'col-span-12'
  return 'col-span-12 lg:col-span-6'
}
