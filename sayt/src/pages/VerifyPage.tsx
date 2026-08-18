import { useEffect, useState, type FormEvent } from 'react'
import { AuthShell } from '../components/AuthShell'
import { OtpInput } from '../components/OtpInput'
import { useAuth } from '../context/AuthContext'
import { RESEND_COOLDOWN_SEC } from '../lib/otp'
import { maskPhone } from '../lib/phone'

export function VerifyPage() {
  const { pending, verifyCode, resendCode, goTo, error, clearError } = useAuth()
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [cooldown, setCooldown] = useState(RESEND_COOLDOWN_SEC)

  useEffect(() => {
    setCode('')
    setCooldown(RESEND_COOLDOWN_SEC)
  }, [pending?.expiresAt])

  useEffect(() => {
    if (cooldown <= 0) return
    const t = window.setTimeout(() => setCooldown((c) => c - 1), 1000)
    return () => window.clearTimeout(t)
  }, [cooldown])

  if (!pending) {
    return (
      <AuthShell title="Sessiya tugagan" subtitle="Qaytadan boshlang.">
        <button type="button" className="btn-primary" onClick={() => goTo('register')}>
          Ro‘yxatdan o‘tish
        </button>
      </AuthShell>
    )
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    clearError()
    setBusy(true)
    try {
      const ok = await verifyCode(code)
      if (!ok) setCode('')
    } finally {
      setBusy(false)
    }
  }

  async function onResend() {
    if (cooldown > 0) return
    clearError()
    await resendCode()
    setCode('')
    setCooldown(RESEND_COOLDOWN_SEC)
  }

  return (
    <AuthShell
      title="Kodni kiriting"
      subtitle={`${maskPhone(pending.phone)} raqamiga 6 xonali kod yuborildi.`}
    >
      <form className="auth-form" onSubmit={onSubmit}>
        <OtpInput value={code} onChange={setCode} autoFocus />

        {error ? <p className="form-error">{error}</p> : null}

        <button type="submit" className="btn-primary" disabled={busy || code.length < 6}>
          {busy ? 'Tekshirilmoqda…' : 'Tasdiqlash'}
        </button>

        <div className="verify-actions">
          <button
            type="button"
            className="text-btn"
            disabled={cooldown > 0}
            onClick={onResend}
          >
            {cooldown > 0 ? `Qayta yuborish (${cooldown}s)` : 'Kodni qayta yuborish'}
          </button>
          <button
            type="button"
            className="text-btn"
            onClick={() =>
              goTo(
                pending.mode === 'login'
                  ? 'login'
                  : pending.mode === 'register'
                    ? 'register'
                    : 'home',
              )
            }
          >
            Orqaga
          </button>
        </div>
      </form>
    </AuthShell>
  )
}
