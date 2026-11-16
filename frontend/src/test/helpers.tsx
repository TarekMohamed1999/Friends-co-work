import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router-dom'

import '@/i18n'
import { applyLanguage } from '@/i18n'
import type { Language } from '@/api/types'

export function renderWith(ui: ReactElement, { route = '/', language = 'en' as Language } = {}) {
  applyLanguage(language)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}
