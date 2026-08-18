import { useEffect } from 'react'
import { useAuth } from '../context/AuthContext'

export function SmsToast() {
  const { smsToast, dismissSmsToast, pending } = useAuth()

  useEffect(() => {
    if (!smsToast) return
    const t = window.setTimeout(() => dismissSmsToast(), 12000)
    return () => window.clearTimeout(t)
  }, [smsToast, dismissSmsToast])

  if (!smsToast || !pending) return null

  return (
    <aside className="sms-toast" role="status" aria-live="polite">
      <div className="sms-toast__brand">Voha SMS</div>
      {smsToast.demo && smsToast.code ? (
        <>
          <p className="sms-toast__text">
            Tasdiqlash kodingiz: <strong>{smsToast.code}</strong>
          </p>
          <p className="sms-toast__hint">
            Demo rejim — Eskiz ulansa, kod telefoningizga SMS orqali keladi
          </p>
        </>
      ) : (
        <>
          <p className="sms-toast__text">Tasdiqlash kodi SMS orqali yuborildi</p>
          <p className="sms-toast__hint">Telefoningizdagi xabarni tekshiring</p>
        </>
      )}
      <button type="button" className="sms-toast__close" onClick={dismissSmsToast} aria-label="Yopish">
        ×
      </button>
    </aside>
  )
}
