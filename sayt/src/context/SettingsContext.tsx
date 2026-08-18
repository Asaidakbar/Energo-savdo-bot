import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { LANG_LABELS, translate, type Lang } from '../i18n/translations'

export type FontSize = 'sm' | 'md' | 'lg'
export type AppTab = 'all' | 'president' | 'cabinet' | 'energo' | 'add' | 'settings'

interface SettingsState {
  lang: Lang
  darkMode: boolean
  compactList: boolean
  fontSize: FontSize
  notifEnabled: boolean
  activeTab: AppTab
  profileOpen: boolean
}

interface SettingsContextValue extends SettingsState {
  setLang: (lang: Lang) => void
  setDarkMode: (value: boolean) => void
  setCompactList: (value: boolean) => void
  setFontSize: (size: FontSize) => void
  setNotifEnabled: (value: boolean) => void
  setActiveTab: (tab: AppTab) => void
  openProfile: () => void
  closeProfile: () => void
  t: (key: string) => string
  langLabels: typeof LANG_LABELS
}

const STORAGE_KEY = 'voha_settings'

const defaults: SettingsState = {
  lang: 'uz',
  darkMode: false,
  compactList: false,
  fontSize: 'md',
  notifEnabled: true,
  activeTab: 'all',
  profileOpen: false,
}

function loadSettings(): SettingsState {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return defaults
    return { ...defaults, ...(JSON.parse(raw) as Partial<SettingsState>) }
  } catch {
    return defaults
  }
}

const SettingsContext = createContext<SettingsContextValue | null>(null)

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SettingsState>(() => loadSettings())

  useEffect(() => {
    const { activeTab: _tab, profileOpen: _profile, ...persistable } = state
    void _tab
    void _profile
    localStorage.setItem(STORAGE_KEY, JSON.stringify(persistable))
  }, [state])

  useEffect(() => {
    const root = document.documentElement
    root.dataset.theme = state.darkMode ? 'dark' : 'light'
    root.dataset.font = state.fontSize
    root.style.fontSize = ({ sm: '14px', md: '16px', lg: '19px' } as const)[state.fontSize]
    root.lang = state.lang === 'ru' ? 'ru' : 'uz'
  }, [state.darkMode, state.fontSize, state.lang])

  const patch = useCallback((partial: Partial<SettingsState>) => {
    setState((prev) => ({ ...prev, ...partial }))
  }, [])

  const t = useCallback((key: string) => translate(state.lang, key), [state.lang])

  const value = useMemo<SettingsContextValue>(
    () => ({
      ...state,
      setLang: (lang) => patch({ lang }),
      setDarkMode: (darkMode) => patch({ darkMode }),
      setCompactList: (compactList) => patch({ compactList }),
      setFontSize: (fontSize) => patch({ fontSize }),
      setNotifEnabled: (notifEnabled) => patch({ notifEnabled }),
      setActiveTab: (activeTab) => patch({ activeTab, profileOpen: false }),
      openProfile: () => patch({ profileOpen: true }),
      closeProfile: () => patch({ profileOpen: false }),
      t,
      langLabels: LANG_LABELS,
    }),
    [state, patch, t],
  )

  return <SettingsContext.Provider value={value}>{children}</SettingsContext.Provider>
}

export function useSettings(): SettingsContextValue {
  const ctx = useContext(SettingsContext)
  if (!ctx) throw new Error('useSettings must be used within SettingsProvider')
  return ctx
}
