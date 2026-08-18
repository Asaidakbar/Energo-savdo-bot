import { useEffect, useState, type FormEvent } from 'react'
import { useAuth } from '../context/AuthContext'
import { useSettings } from '../context/SettingsContext'
import { RESEND_COOLDOWN_SEC } from '../lib/otp'
import { maskPhone, normalizePhone } from '../lib/phone'
import { AvatarPicker } from './AvatarPicker'
import { OtpInput } from './OtpInput'
import { PhoneInput } from './PhoneInput'

export function ProfileView() {
  const {
    user,
    pending,
    error,
    clearError,
    updateProfile,
    startPhoneChange,
    verifyCode,
    resendCode,
    cancelPhoneChange,
  } = useAuth()
  const { t, closeProfile } = useSettings()

  const [firstName, setFirstName] = useState(user?.firstName ?? '')
  const [lastName, setLastName] = useState(user?.lastName ?? '')
  const [phone, setPhone] = useState(user?.phone ?? '+998')
  const [avatarFile, setAvatarFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<string | null>(user?.avatar ?? null)
  const [resetAvatar, setResetAvatar] = useState(false)
  const [busy, setBusy] = useState(false)
  const [success, setSuccess] = useState<string | null>(null)
  const [otp, setOtp] = useState('')
  const [cooldown, setCooldown] = useState(0)

  const phonePending = pending?.mode === 'phone-change'

  useEffect(() => {
    if (!user) return
    setFirstName(user.firstName)
    setLastName(user.lastName)
    setPhone(user.phone)
    setPreview(user.avatar)
    setAvatarFile(null)
    setResetAvatar(false)
  }, [user])

  useEffect(() => {
    if (!phonePending) {
      setOtp('')
      setCooldown(0)
      return
    }
    setOtp('')
    setCooldown(RESEND_COOLDOWN_SEC)
  }, [phonePending, pending?.expiresAt])

  useEffect(() => {
    if (cooldown <= 0) return
    const timer = window.setTimeout(() => setCooldown((c) => c - 1), 1000)
    return () => window.clearTimeout(timer)
  }, [cooldown])

  if (!user) return null
  const currentUser = user

  async function onSave(e: FormEvent) {
    e.preventDefault()
    clearError()
    setSuccess(null)
    setBusy(true)

    try {
      const saved = await updateProfile({
        firstName,
        lastName,
        avatarFile,
        avatarDataUrl: avatarFile || resetAvatar ? null : preview,
        resetAvatarToDefault: resetAvatar,
      })
      if (!saved) return

      const nextPhone = normalizePhone(phone)
      if (nextPhone !== currentUser.phone) {
        const started = await startPhoneChange(nextPhone)
        if (started) {
          setSuccess(t('profile_otp_sent'))
        }
        return
      }

      setSuccess(t('profile_saved'))
      setAvatarFile(null)
      setResetAvatar(false)
    } finally {
      setBusy(false)
    }
  }

  async function onVerifyOtp(e: FormEvent) {
    e.preventDefault()
    clearError()
    setBusy(true)
    try {
      const ok = await verifyCode(otp)
      if (ok) {
        setSuccess(t('profile_phone_updated'))
        setOtp('')
        setAvatarFile(null)
        setResetAvatar(false)
      } else {
        setOtp('')
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="profile-view">
      <header className="profile-head">
        <button
          type="button"
          className="back-btn"
          onClick={() => {
            cancelPhoneChange()
            closeProfile()
          }}
        >
          ← {t('profile_back')}
        </button>
        <h1>{t('profile_title')}</h1>
        <p className="lede">{t('profile_subtitle')}</p>
      </header>

      {phonePending && pending ? (
        <form className="profile-card" onSubmit={onVerifyOtp}>
          <h2>{t('profile_verify_title')}</h2>
          <p className="settings-hint">
            {t('profile_verify_desc').replace('{phone}', maskPhone(pending.phone))}
          </p>
          <OtpInput value={otp} onChange={setOtp} autoFocus />
          {error ? <p className="form-error">{error}</p> : null}
          {success ? <p className="form-success">{success}</p> : null}
          <button type="submit" className="btn-primary" disabled={busy || otp.length < 6}>
            {busy ? t('profile_checking') : t('profile_confirm')}
          </button>
          <div className="verify-actions">
            <button
              type="button"
              className="text-btn"
              disabled={cooldown > 0}
              onClick={async () => {
                clearError()
                await resendCode()
                setOtp('')
                setCooldown(RESEND_COOLDOWN_SEC)
              }}
            >
              {cooldown > 0
                ? `${t('profile_resend')} (${cooldown}s)`
                : t('profile_resend')}
            </button>
            <button
              type="button"
              className="text-btn"
              onClick={() => {
                cancelPhoneChange()
                setPhone(currentUser.phone)
                setSuccess(null)
              }}
            >
              {t('profile_cancel_phone')}
            </button>
          </div>
        </form>
      ) : (
        <form className="profile-card" onSubmit={onSave}>
          <AvatarPicker
            preview={preview}
            onChange={(file, url) => {
              setAvatarFile(file)
              if (file && url) {
                setPreview(url)
                setResetAvatar(false)
              } else {
                setPreview(null)
                setResetAvatar(true)
              }
            }}
          />

          <div className="field-grid">
            <label className="field">
              <span>{t('profile_first_name')}</span>
              <input
                value={firstName}
                onChange={(e) => setFirstName(e.target.value)}
                autoComplete="given-name"
                required
              />
            </label>
            <label className="field">
              <span>{t('profile_last_name')}</span>
              <input
                value={lastName}
                onChange={(e) => setLastName(e.target.value)}
                autoComplete="family-name"
                required
              />
            </label>
          </div>

          <label className="field">
            <span>{t('profile_phone')}</span>
            <PhoneInput value={phone} onChange={setPhone} required />
            <small className="field-hint">{t('profile_phone_hint')}</small>
          </label>

          {error ? <p className="form-error">{error}</p> : null}
          {success ? <p className="form-success">{success}</p> : null}

          <button type="submit" className="btn-primary" disabled={busy}>
            {busy ? t('profile_saving') : t('profile_save')}
          </button>
        </form>
      )}
    </section>
  )
}

