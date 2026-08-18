import { useMemo, useState } from 'react'
import { useDocuments } from '../context/DocumentsContext'
import { useSettings, type AppTab } from '../context/SettingsContext'
import type { DecisionCategory } from '../types'
import { EmptyState } from './EmptyState'

const TITLE_KEYS: Record<Exclude<AppTab, 'settings' | 'add'>, string> = {
  all: 'section_all',
  president: 'section_president',
  cabinet: 'section_cabinet',
  energo: 'section_energo',
}

const CATEGORY_LABEL: Record<DecisionCategory, string> = {
  president: 'cat_president',
  cabinet: 'cat_cabinet',
  energo: 'cat_energo',
}

function tabToCategory(tab: Exclude<AppTab, 'settings' | 'add'>): DecisionCategory | null {
  if (tab === 'all') return null
  return tab
}

export function DocumentsView({ tab }: { tab: Exclude<AppTab, 'settings' | 'add'> }) {
  const { t, compactList } = useSettings()
  const { decisions, selectDecision } = useDocuments()
  const [query, setQuery] = useState('')

  const filtered = useMemo(() => {
    const category = tabToCategory(tab)
    const q = query.trim().toLowerCase()
    return decisions.filter((d) => {
      if (category && d.category !== category) return false
      if (!q) return true
      return (
        d.title.toLowerCase().includes(q) ||
        d.meta.toLowerCase().includes(q) ||
        (d.fileName?.toLowerCase().includes(q) ?? false)
      )
    })
  }, [decisions, query, tab])

  return (
    <section className={`docs-view${compactList ? ' is-compact' : ''}`}>
      <header className="docs-head">
        <div>
          <h1>{t(TITLE_KEYS[tab])}</h1>
          <p className="docs-count">
            {filtered.length} {t('docs_count')}
          </p>
        </div>
      </header>

      <div className="docs-toolbar">
        <input
          className="docs-search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t('search_placeholder')}
          aria-label={t('search_placeholder')}
        />
      </div>

      {filtered.length === 0 ? (
        <EmptyState />
      ) : (
        <ul className="decision-list">
          {filtered.map((d) => (
            <li key={d.id}>
              <button
                type="button"
                className="decision-card"
                onClick={() => selectDecision(d.id)}
              >
                <span className={`decision-cat decision-cat--${d.category}`}>
                  {t(CATEGORY_LABEL[d.category])}
                </span>
                <span className="decision-card__title">{d.title}</span>
                <span className="decision-card__meta">{d.meta}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
