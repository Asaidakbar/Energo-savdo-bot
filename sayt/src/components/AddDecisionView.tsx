import { useState, type FormEvent } from 'react'
import { useAuth } from '../context/AuthContext'
import { useDocuments } from '../context/DocumentsContext'
import { useSettings } from '../context/SettingsContext'
import { extractDocxHtml } from '../lib/docx'
import type { DecisionCategory } from '../types'

const CATEGORIES: DecisionCategory[] = ['president', 'cabinet', 'energo']

const CAT_LABEL: Record<DecisionCategory, string> = {
  president: 'cat_president',
  cabinet: 'cat_cabinet',
  energo: 'cat_energo',
}

export function AddDecisionView() {
  const { user } = useAuth()
  const { t, setActiveTab } = useSettings()
  const { createDecision, selectDecision } = useDocuments()

  const [title, setTitle] = useState('')
  const [meta, setMeta] = useState('')
  const [category, setCategory] = useState<DecisionCategory>('president')
  const [fileName, setFileName] = useState<string | null>(null)
  const [contentHtml, setContentHtml] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [parsing, setParsing] = useState(false)

  if (!user || !user.isAdmin) {
    return (
      <section className="add-decision">
        <header className="docs-head">
          <h1>{t('nav_add')}</h1>
          <p className="lede">{t('add_admin_only')}</p>
        </header>
      </section>
    )
  }

  const admin = user

  async function onFileChange(file: File | null) {
    setError(null)
    setFileName(null)
    setContentHtml('')
    if (!file) return

    setParsing(true)
    try {
      const html = await extractDocxHtml(file)
      setContentHtml(html)
      setFileName(file.name)
    } catch (err) {
      setError(err instanceof Error ? err.message : t('add_file_error'))
    } finally {
      setParsing(false)
    }
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)

    if (!title.trim() || !meta.trim()) {
      setError(t('add_required'))
      return
    }
    if (!contentHtml) {
      setError(t('add_need_file'))
      return
    }

    setBusy(true)
    try {
      const created = createDecision({
        title,
        meta,
        category,
        contentHtml,
        fileName: fileName ?? undefined,
        createdBy: admin.id,
      })
      setTitle('')
      setMeta('')
      setFileName(null)
      setContentHtml('')
      setCategory('president')
      selectDecision(created.id)
      setActiveTab(category === 'president' ? 'president' : category === 'cabinet' ? 'cabinet' : 'energo')
    } catch {
      setError(t('add_save_error'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="add-decision">
      <header className="docs-head">
        <h1>{t('nav_add')}</h1>
        <p className="lede">{t('add_subtitle')}</p>
      </header>

      <form className="add-form" onSubmit={onSubmit}>
        <label className="field">
          <span>{t('add_title')}</span>
          <textarea
            className="add-title-input"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder={t('add_title_ph')}
            rows={3}
            required
          />
        </label>

        <label className="field">
          <span>{t('add_meta')}</span>
          <textarea
            className="add-meta-input"
            value={meta}
            onChange={(e) => setMeta(e.target.value)}
            placeholder={t('add_meta_ph')}
            rows={3}
            required
          />
        </label>

        <div className="field">
          <span>{t('add_category')}</span>
          <div className="cat-picker" role="group" aria-label={t('add_category')}>
            {CATEGORIES.map((c) => (
              <button
                key={c}
                type="button"
                className={`cat-picker__btn${category === c ? ' is-active' : ''} cat-picker__btn--${c}`}
                onClick={() => setCategory(c)}
              >
                {t(CAT_LABEL[c])}
              </button>
            ))}
          </div>
        </div>

        <div className="field">
          <span>{t('add_file')}</span>
          <label className={`file-drop${fileName ? ' has-file' : ''}`}>
            <input
              type="file"
              accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
              className="sr-only"
              onChange={(e) => onFileChange(e.target.files?.[0] ?? null)}
            />
            {parsing ? (
              <span>{t('add_parsing')}</span>
            ) : fileName ? (
              <>
                <strong>{fileName}</strong>
                <small>{t('add_file_ready')}</small>
              </>
            ) : (
              <>
                <strong>{t('add_file_cta')}</strong>
                <small>{t('add_file_hint')}</small>
              </>
            )}
          </label>
        </div>

        {contentHtml ? (
          <div className="add-preview">
            <h2>{t('add_preview')}</h2>
            <div className="decision-body decision-body--preview" dangerouslySetInnerHTML={{ __html: contentHtml }} />
          </div>
        ) : null}

        {error ? <p className="form-error">{error}</p> : null}

        <div className="add-form__actions">
          <button
            type="submit"
            className="btn-primary add-form__submit"
            disabled={busy || parsing}
          >
            {busy ? t('add_saving') : t('add_submit')}
          </button>
        </div>
      </form>
    </section>
  )
}
