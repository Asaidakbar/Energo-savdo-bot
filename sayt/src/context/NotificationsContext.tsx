import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from 'react'

export interface AppNotification {
  id: string
  titleKey: string
  bodyKey: string
  createdAt: string
  read: boolean
}

interface NotificationsContextValue {
  notifications: AppNotification[]
  unreadCount: number
  open: boolean
  setOpen: (open: boolean) => void
  markAllRead: () => void
  markRead: (id: string) => void
  ensureWelcome: () => void
}

const STORAGE_KEY = 'voha_notifications'
const NotificationsContext = createContext<NotificationsContextValue | null>(null)

function loadNotifications(): AppNotification[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return raw ? (JSON.parse(raw) as AppNotification[]) : []
  } catch {
    return []
  }
}

function saveNotifications(items: AppNotification[]) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(items))
}

export function NotificationsProvider({ children }: { children: ReactNode }) {
  const [notifications, setNotifications] = useState<AppNotification[]>(() => loadNotifications())
  const [open, setOpen] = useState(false)

  const persist = useCallback((items: AppNotification[]) => {
    setNotifications(items)
    saveNotifications(items)
  }, [])

  const ensureWelcome = useCallback(() => {
    const current = loadNotifications()
    if (current.length > 0) return

    const now = new Date().toISOString()
    const seed: AppNotification[] = [
      {
        id: crypto.randomUUID(),
        titleKey: 'notif_welcome_title',
        bodyKey: 'notif_welcome_body',
        createdAt: now,
        read: false,
      },
      {
        id: crypto.randomUUID(),
        titleKey: 'notif_system_title',
        bodyKey: 'notif_system_body',
        createdAt: now,
        read: false,
      },
    ]
    persist(seed)
  }, [persist])

  const markAllRead = useCallback(() => {
    persist(notifications.map((n) => ({ ...n, read: true })))
  }, [notifications, persist])

  const markRead = useCallback(
    (id: string) => {
      persist(notifications.map((n) => (n.id === id ? { ...n, read: true } : n)))
    },
    [notifications, persist],
  )

  const unreadCount = useMemo(
    () => notifications.filter((n) => !n.read).length,
    [notifications],
  )

  const value = useMemo(
    () => ({
      notifications,
      unreadCount,
      open,
      setOpen,
      markAllRead,
      markRead,
      ensureWelcome,
    }),
    [notifications, unreadCount, open, markAllRead, markRead, ensureWelcome],
  )

  return (
    <NotificationsContext.Provider value={value}>{children}</NotificationsContext.Provider>
  )
}

export function useNotifications(): NotificationsContextValue {
  const ctx = useContext(NotificationsContext)
  if (!ctx) throw new Error('useNotifications must be used within NotificationsProvider')
  return ctx
}
