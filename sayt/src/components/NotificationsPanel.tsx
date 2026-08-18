import { useSettings } from '../context/SettingsContext'
import { useNotifications } from '../context/NotificationsContext'

export function NotificationsPanel() {
  const { t } = useSettings()
  const { open, setOpen, notifications, markAllRead, markRead, unreadCount } = useNotifications()

  if (!open) return null

  return (
    <>
      <button
        type="button"
        className="notif-backdrop"
        aria-label={t('close')}
        onClick={() => setOpen(false)}
      />
      <aside className="notif-panel" role="dialog" aria-label={t('notifications')}>
        <div className="notif-panel__head">
          <h2>{t('notifications')}</h2>
          {unreadCount > 0 ? (
            <button type="button" className="text-btn" onClick={markAllRead}>
              {t('mark_all_read')}
            </button>
          ) : null}
        </div>

        {notifications.length === 0 ? (
          <p className="notif-empty">{t('no_notifications')}</p>
        ) : (
          <ul className="notif-list">
            {notifications.map((n) => (
              <li key={n.id}>
                <button
                  type="button"
                  className={`notif-item${n.read ? '' : ' is-unread'}`}
                  onClick={() => markRead(n.id)}
                >
                  <span className="notif-item__title">{t(n.titleKey)}</span>
                  <span className="notif-item__body">{t(n.bodyKey)}</span>
                  <span className="notif-item__time">{t('today')}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </aside>
    </>
  )
}
