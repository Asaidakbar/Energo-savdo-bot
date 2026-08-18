import { useAuth } from '../context/AuthContext'
import { useDocuments } from '../context/DocumentsContext'
import { useSettings, type AppTab } from '../context/SettingsContext'
import {
  IconCabinet,
  IconDocs,
  IconEnergo,
  IconPlus,
  IconPresident,
  IconSettings,
} from './icons'

const baseItems: Array<{
  id: AppTab
  icon: typeof IconDocs
  labelKey: string
  shortKey: string
  adminOnly?: boolean
}> = [
  { id: 'all', icon: IconDocs, labelKey: 'nav_all', shortKey: 'nav_all_short' },
  { id: 'president', icon: IconPresident, labelKey: 'nav_president', shortKey: 'nav_president_short' },
  { id: 'cabinet', icon: IconCabinet, labelKey: 'nav_cabinet', shortKey: 'nav_cabinet_short' },
  { id: 'energo', icon: IconEnergo, labelKey: 'nav_energo', shortKey: 'nav_energo_short' },
  { id: 'add', icon: IconPlus, labelKey: 'nav_add', shortKey: 'nav_add_short', adminOnly: true },
  { id: 'settings', icon: IconSettings, labelKey: 'nav_settings', shortKey: 'nav_settings_short' },
]

export function BottomNav() {
  const { user } = useAuth()
  const { activeTab, setActiveTab, t } = useSettings()
  const { clearSelection } = useDocuments()

  const items = baseItems.filter((item) => !item.adminOnly || user?.isAdmin)

  return (
    <nav className="bottom-nav" aria-label="Asosiy menyu">
      {items.map((item) => {
        const Icon = item.icon
        const active = activeTab === item.id
        return (
          <button
            key={item.id}
            type="button"
            className={`bottom-nav__item${active ? ' is-active' : ''}`}
            onClick={() => {
              clearSelection()
              setActiveTab(item.id)
            }}
            aria-current={active ? 'page' : undefined}
            title={t(item.labelKey)}
          >
            <span className="bottom-nav__icon-wrap">
              <Icon className="nav-icon" />
            </span>
            <span className="bottom-nav__label">{t(item.shortKey)}</span>
          </button>
        )
      })}
    </nav>
  )
}
