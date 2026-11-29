// Shared TypeScript types for API request/response models.
// Implemented fully in M-1.

export interface ApiError {
  error: {
    code: string
    message: string
    details: Record<string, unknown>
  }
}

export interface Page<T> {
  total: number
  page: number
  page_size: number
  items: T[]
}
