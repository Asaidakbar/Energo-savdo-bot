import { useState, type FormEvent } from 'react'
import { AuthShell } from '../components/AuthShell'
import { PhoneInput } from '../components/PhoneInput'
import { useAuth } from '../context/AuthContext'

export function LoginPage() {
  const { startLogin, goTo, error, clearError } = useAuth()
  const [phone, setPhone] = useState('+998')
  const [busy, setBusy] = useState(false)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    clearError()
    setBusy(true)
    try {
      await startLogin(phone)
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Kirish" subtitle="Telefon raqamingizga yangi tasdiqlash kodi yuboriladi.">
      <form className="auth-form" onSubmit={onSubmit}>
        <label className="field">
          <span>Telefon raqam</span>
          <PhoneInput value={phone} onChange={setPhone} required />
        </label>

        {error ? <p className="form-error">{error}</p> : null}

        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? 'Tekshirilmoqda…' : 'Kod olish'}
        </button>

        <p className="auth-switch">
          Yangi foydalanuvchimisiz?{' '}
          <button type="button" className="link-btn" onClick={() => goTo('register')}>
            Ro‘yxatdan o‘tish
          </button>
        </p>
      </form>
    </AuthShell>
  )
}
