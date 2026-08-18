import { useAuth } from '../context/AuthContext'
import { useSettings, type FontSize } from '../context/SettingsContext'
import { formatPhoneDisplay } from '../lib/phone'
import type { Lang } from '../i18n/translations'

export function SettingsView() {
  const { user, logout } = useAuth()
  const {
    t,
    lang,
    setLang,
    langLabels,
    darkMode,
    setDarkMode,
    compactList,
    setCompactList,
    fontSize,
    setFontSize,
    notifEnabled,
    setNotifEnabled,
    openProfile,
  } = useSettings()

  if (!user) return null

  const langs: Lang[] = ['uz', 'uzc', 'ru']
  const sizes: FontSize[] = ['sm', 'md', 'lg']
  const sizeLabels: Record<FontSize, string> = {
    sm: t('settings_size_sm'),
    md: t('settings_size_md'),
    lg: t('settings_size_lg'),
  }

  return (
    <section className="settings-view">
      <header className="docs-head">
        <h1>{t('settings_title')}</h1>
      </header>

      <div className="settings-stack">
        <article className="settings-card">
          <h2>{t('settings_appearance')}</h2>

          <label className="settings-row">
            <span>
              <strong>{t('settings_dark')}</strong>
              <small>{t('settings_dark_desc')}</small>
            </span>
            <input
              type="checkbox"
              className="toggle"
              checked={darkMode}
              onChange={(e) => setDarkMode(e.target.checked)}
            />
          </label>

          <label className="settings-row">
            <span>
              <strong>{t('settings_compact')}</strong>
              <small>{t('settings_compact_desc')}</small>
            </span>
            <input
              type="checkbox"
              className="toggle"
              checked={compactList}
              onChange={(e) => setCompactList(e.target.checked)}
            />
          </label>

          <div className="settings-block">
            <div className="settings-block__label">
              <strong>{t('settings_fontsize')}</strong>
              <small>{t('settings_fontsize_desc')}</small>
            </div>
            <div className="seg-control" role="group" aria-label={t('settings_fontsize')}>
              {sizes.map((size) => (
                <button
                  key={size}
                  type="button"
                  className={fontSize === size ? 'is-active' : ''}
                  onClick={() => setFontSize(size)}
                >
                  {sizeLabels[size]}
                </button>
              ))}
            </div>
          </div>
        </article>

        <article className="settings-card">
          <h2>{t('settings_language')}</h2>
          <p className="settings-hint">{t('settings_language_desc')}</p>
          <div className="lang-grid" role="group" aria-label={t('settings_language')}>
            {langs.map((code) => (
              <button
                key={code}
                type="button"
                className={`lang-btn${lang === code ? ' is-active' : ''}`}
                onClick={() => setLang(code)}
              >
                {langLabels[code]}
              </button>
            ))}
          </div>
        </article>

        <article className="settings-card">
          <h2>{t('settings_notifications')}</h2>
          <label className="settings-row">
            <span>
              <strong>{t('settings_notif_push')}</strong>
              <small>{t('settings_notif_push_desc')}</small>
            </span>
            <input
              type="checkbox"
              className="toggle"
              checked={notifEnabled}
              onChange={(e) => setNotifEnabled(e.target.checked)}
            />
          </label>
        </article>

        <article className="settings-card">
          <h2>{t('settings_account')}</h2>
          <button type="button" className="account-row account-row-btn" onClick={openProfile}>
            <img src={user.avatar} alt="" />
            <div>
              <strong>
                {user.firstName} {user.lastName}
              </strong>
              <small>
                {t('settings_phone')}: {formatPhoneDisplay(user.phone)}
              </small>
              <small className="account-link">{t('profile_open')}</small>
            </div>
          </button>
          <button type="button" className="danger-btn" onClick={logout}>
            <span>{t('settings_logout')}</span>
            <small>{t('settings_logout_desc')}</small>
          </button>
        </article>

        <article className="settings-card settings-about">
          <h2>{t('settings_about')}</h2>
          <p>
            {t('settings_version')}: 1.0.0 · Voha
          </p>
        </article>
      </div>
    </section>
  )
}
