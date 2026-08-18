import { useEffect } from 'react'
import { useAuth } from '../context/AuthContext'
import { useDocuments } from '../context/DocumentsContext'
import { useNotifications } from '../context/NotificationsContext'
import { useSettings } from '../context/SettingsContext'
import { IconBell } from './icons'

export function TopBar() {
  const { user } = useAuth()
  const { t, openProfile, profileOpen } = useSettings()
  const { unreadCount, open, setOpen, ensureWelcome } = useNotifications()
  const { clearSelection } = useDocuments()

  useEffect(() => {
    ensureWelcome()
  }, [ensureWelcome])

  if (!user) return null

  return (
    <header className="topbar">
      <button
        type="button"
        className={`topbar-user${profileOpen ? ' is-active' : ''}`}
        onClick={() => {
          setOpen(false)
          clearSelection()
          openProfile()
        }}
        aria-label={t('profile_title')}
      >
        <img className="topbar-avatar" src={user.avatar} alt="" />
        <div className="topbar-meta">
          <p className="topbar-hello">{t('welcome_back')}</p>
          <p className="topbar-name">
            {user.firstName} {user.lastName}
          </p>
        </div>
      </button>

      <button
        type="button"
        className={`notif-btn${open ? ' is-active' : ''}`}
        onClick={() => setOpen(!open)}
        aria-label={t('notifications')}
        aria-expanded={open}
      >
        <IconBell className="nav-icon" />
        {unreadCount > 0 ? (
          <span className="notif-badge">{unreadCount > 9 ? '9+' : unreadCount}</span>
        ) : null}
      </button>
    </header>
  )
}
