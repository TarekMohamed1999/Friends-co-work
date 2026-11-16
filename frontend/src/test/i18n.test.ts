import { describe, expect, it } from 'vitest'

import ar from '@/i18n/locales/ar.json'
import en from '@/i18n/locales/en.json'

function keys(obj: Record<string, unknown>, prefix = ''): string[] {
  return Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === 'object' ? keys(v as Record<string, unknown>, `${prefix}${k}.`) : [`${prefix}${k}`],
  )
}

describe('translations', () => {
  it('English and Arabic have exactly the same keys', () => {
    expect(keys(ar).sort()).toEqual(keys(en).sort())
  })
  it('no value is empty and Arabic is not a copy of English', () => {
    const flat = (o: Record<string, unknown>): Record<string, string> =>
      Object.fromEntries(keys(o).map((k) => [k, k.split('.').reduce<unknown>((a, p) => (a as Record<string, unknown>)[p], o) as string]))
    const e = flat(en), a = flat(ar)
    for (const k of Object.keys(e)) {
      expect(e[k].trim(), k).not.toBe('')
      expect(a[k].trim(), k).not.toBe('')
    }
    const same = Object.keys(e).filter((k) => e[k] === a[k] && /[A-Za-z]{4,}/.test(e[k]))
    expect(same).toEqual([])
  })
})
