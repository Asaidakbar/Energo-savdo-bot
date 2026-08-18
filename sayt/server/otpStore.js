const OTP_TTL_MS = 5 * 60 * 1000

/** @type {Map<string, { code: string, expiresAt: number, attempts: number }>} */
const store = new Map()

export function createAndStoreOtp(phone) {
  const code = String(Math.floor(100000 + Math.random() * 900000))
  store.set(phone, {
    code,
    expiresAt: Date.now() + OTP_TTL_MS,
    attempts: 0,
  })
  return code
}

export function getDemoCode(phone) {
  return store.get(phone)?.code ?? null
}

export function verifyStoredOtp(phone, code) {
  const entry = store.get(phone)
  if (!entry) {
    return { ok: false, error: 'Kod topilmadi. Qayta yuboring.', shouldResend: true }
  }

  if (Date.now() > entry.expiresAt) {
    store.delete(phone)
    return { ok: false, error: 'Kod muddati tugadi. Yangi kod yuborildi.', shouldResend: true }
  }

  entry.attempts += 1
  if (entry.code !== code) {
    if (entry.attempts >= 5) {
      store.delete(phone)
      return {
        ok: false,
        error: "Ko‘p noto‘g‘ri urinish. Yangi kod yuboring.",
        shouldResend: true,
      }
    }
    return {
      ok: false,
      error: "Kod noto‘g‘ri.",
      shouldResend: false,
    }
  }

  store.delete(phone)
  return { ok: true }
}
