import { AddDecisionView } from '../components/AddDecisionView'
import { BottomNav } from '../components/BottomNav'
import { DecisionDetailView } from '../components/DecisionDetailView'
import { DocumentsView } from '../components/DocumentsView'
import { NotificationsPanel } from '../components/NotificationsPanel'
import { ProfileView } from '../components/ProfileView'
import { SettingsView } from '../components/SettingsView'
import { TopBar } from '../components/TopBar'
import { useAuth } from '../context/AuthContext'
import { useDocuments } from '../context/DocumentsContext'
import { useSettings } from '../context/SettingsContext'

export function HomePage() {
  const { user } = useAuth()
  const { activeTab, profileOpen } = useSettings()
  const { selectedId } = useDocuments()

  if (!user) return null

  let mainContent
  if (profileOpen) {
    mainContent = <ProfileView />
  } else if (selectedId) {
    mainContent = <DecisionDetailView />
  } else if (activeTab === 'settings') {
    mainContent = <SettingsView />
  } else if (activeTab === 'add') {
    mainContent = <AddDecisionView />
  } else {
    mainContent = <DocumentsView tab={activeTab} />
  }

  return (
    <div className="app-shell">
      <div className="app-atmosphere" aria-hidden="true" />

      <div className="app-frame">
        <TopBar />
        <NotificationsPanel />

        <main className="app-main" key={profileOpen ? 'profile' : selectedId ?? activeTab}>
          {mainContent}
        </main>

        <BottomNav />
      </div>
    </div>
  )
}
