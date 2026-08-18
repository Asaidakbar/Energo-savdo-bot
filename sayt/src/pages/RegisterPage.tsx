import { useState, type FormEvent } from 'react'
import { AvatarPicker } from '../components/AvatarPicker'
import { AuthShell } from '../components/AuthShell'
import { PhoneInput } from '../components/PhoneInput'
import { useAuth } from '../context/AuthContext'

export function RegisterPage() {
  const { startRegister, goTo, error, clearError } = useAuth()
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [phone, setPhone] = useState('+998')
  const [avatarFile, setAvatarFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    clearError()
    setBusy(true)
    try {
      await startRegister({ firstName, lastName, phone, avatarFile })
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell
      title="Ro‘yxatdan o‘tish"
      subtitle="Profilingizni yarating — telefon orqali tasdiqlaymiz."
    >
      <form className="auth-form" onSubmit={onSubmit}>
        <AvatarPicker
          preview={preview}
          onChange={(file, url) => {
            setAvatarFile(file)
            setPreview(url)
          }}
        />

        <div className="field-grid">
          <label className="field">
            <span>Ism</span>
            <input
              value={firstName}
              onChange={(e) => setFirstName(e.target.value)}
              placeholder="Ismingizni kiriting"
              autoComplete="given-name"
              required
            />
          </label>
          <label className="field">
            <span>Familiya</span>
            <input
              value={lastName}
              onChange={(e) => setLastName(e.target.value)}
              placeholder="Familiyangizni kiriting"
              autoComplete="family-name"
              required
            />
          </label>
        </div>

        <label className="field">
          <span>Telefon raqam</span>
          <PhoneInput value={phone} onChange={setPhone} required />
        </label>

        {error ? <p className="form-error">{error}</p> : null}

        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? 'Yuborilmoqda…' : 'Davom etish'}
        </button>

        <p className="auth-switch">
          Allaqachon akkauntingiz bormi?{' '}
          <button type="button" className="link-btn" onClick={() => goTo('login')}>
            Kirish
          </button>
        </p>
      </form>
    </AuthShell>
  )
}
