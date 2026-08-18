import { AuthProvider, useAuth } from './context/AuthContext'
import { DocumentsProvider } from './context/DocumentsContext'
import { NotificationsProvider } from './context/NotificationsContext'
import { SettingsProvider } from './context/SettingsContext'
import { SmsToast } from './components/SmsToast'
import { RegisterPage } from './pages/RegisterPage'
import { LoginPage } from './pages/LoginPage'
import { VerifyPage } from './pages/VerifyPage'
import { HomePage } from './pages/HomePage'

function Router() {
  const { screen } = useAuth()

  switch (screen) {
    case 'login':
      return <LoginPage />
    case 'verify':
      return <VerifyPage />
    case 'home':
      return <HomePage />
    case 'register':
    default:
      return <RegisterPage />
  }
}

export default function App() {
  return (
    <SettingsProvider>
      <NotificationsProvider>
        <AuthProvider>
          <DocumentsProvider>
            <Router />
            <SmsToast />
          </DocumentsProvider>
        </AuthProvider>
      </NotificationsProvider>
    </SettingsProvider>
  )
}
