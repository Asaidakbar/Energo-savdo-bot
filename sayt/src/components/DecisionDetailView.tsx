import { useDocuments } from '../context/DocumentsContext'
import { useSettings } from '../context/SettingsContext'
import type { DecisionCategory } from '../types'

const CATEGORY_LABEL: Record<DecisionCategory, string> = {
  president: 'cat_president',
  cabinet: 'cat_cabinet',
  energo: 'cat_energo',
}

export function DecisionDetailView() {
  const { t } = useSettings()
  const { decisions, selectedId, clearSelection } = useDocuments()
  const decision = decisions.find((d) => d.id === selectedId)

  if (!decision) {
    return (
      <section className="decision-detail">
        <button type="button" className="back-btn" onClick={clearSelection}>
          ← {t('profile_back')}
        </button>
        <p className="lede">{t('empty_title')}</p>
      </section>
    )
  }

  return (
    <section className="decision-detail">
      <button type="button" className="back-btn" onClick={clearSelection}>
        ← {t('profile_back')}
      </button>

      <article className="decision-sheet">
        <div className="decision-sheet__top">
          <span className={`decision-cat decision-cat--${decision.category}`}>
            {t(CATEGORY_LABEL[decision.category])}
          </span>
          <p className="decision-sheet__meta">{decision.meta}</p>
        </div>

        <h1 className="decision-sheet__title">{decision.title}</h1>

        <div className="decision-ornament" aria-hidden="true">
          <span />
        </div>

        <div
          className="decision-body"
          dangerouslySetInnerHTML={{ __html: decision.contentHtml }}
        />
      </article>
    </section>
  )
}
