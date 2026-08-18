import { useSettings } from '../context/SettingsContext'
import { IconEmptyFolder } from './icons'

export function EmptyState() {
  const { t } = useSettings()

  return (
    <div className="empty-state">
      <div className="empty-state__icon">
        <IconEmptyFolder className="empty-folder" />
      </div>
      <h3>{t('empty_title')}</h3>
      <p>{t('empty_desc')}</p>
    </div>
  )
}
