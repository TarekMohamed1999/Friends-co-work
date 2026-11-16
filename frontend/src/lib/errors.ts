import type { TFunction } from 'i18next'

import { ApiError } from '@/api/client'

/** A plain-language message for any error; server messages are kept when they are already readable. */
export function messageOf(error: unknown, t: TFunction): string {
  if (error instanceof ApiError) {
    if (error.type === 'NetworkError') return t('common.network')
    if (error.status === 403) return t('common.forbidden')
    if (error.status >= 500) return t('common.serverError')
    return error.message
  }
  return t('common.serverError')
}
