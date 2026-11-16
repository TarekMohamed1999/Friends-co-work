import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'

import type { Language } from '@/api/types'
import ar from './locales/ar.json'
import en from './locales/en.json'

export const LANGUAGES: Language[] = ['en', 'ar']
const KEY = 'cw_lang'

export function storedLanguage(): Language {
  try {
    const v = localStorage.getItem(KEY)
    if (v === 'en' || v === 'ar') return v
  } catch {
    /* storage can be blocked; fall back */
  }
  return 'en'
}

void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, ar: { translation: ar } },
  lng: storedLanguage(),
  fallbackLng: 'en',
  interpolation: { escapeValue: false },
})

/** Switch the labels AND the page direction (right-to-left for Arabic). */
export function applyLanguage(language: Language) {
  void i18n.changeLanguage(language)
  document.documentElement.lang = language
  document.documentElement.dir = language === 'ar' ? 'rtl' : 'ltr'
  try {
    localStorage.setItem(KEY, language)
  } catch {
    /* ignore */
  }
}

/** Pick the Arabic or English field of an API object, e.g. pick(dept, 'name'). */
export function pick(obj: object, field: string, language: string): string {
  const o = obj as Record<string, unknown>
  const ar = o[`${field}_ar`]
  const en = o[`${field}_en`]
  return String((language === 'ar' ? ar || en : en || ar) ?? '')
}

export default i18n
