const ESKIZ_BASE = 'https://notify.eskiz.uz/api'

let cachedToken = null
let tokenExpiresAt = 0

async function loginEskiz() {
  const email = process.env.ESKIZ_EMAIL
  const password = process.env.ESKIZ_PASSWORD
  if (!email || !password) {
    throw new Error('ESKIZ_EMAIL / ESKIZ_PASSWORD sozlanmagan')
  }

  const res = await fetch(`${ESKIZ_BASE}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })

  const data = await res.json().catch(() => ({}))
  if (!res.ok || !data?.data?.token) {
    throw new Error(data?.message || 'Eskiz login muvaffaqiyatsiz')
  }

  cachedToken = data.data.token
  // Token ~30 kun, lekin ehtiyot uchun 24 soat cache
  tokenExpiresAt = Date.now() + 24 * 60 * 60 * 1000
  return cachedToken
}

async function getToken() {
  if (cachedToken && Date.now() < tokenExpiresAt) return cachedToken
  return loginEskiz()
}

/**
 * @param {string} phone +998XXXXXXXXX
 * @param {string} code 6-digit
 */
export async function sendOtpSms(phone, code) {
  const token = await getToken()
  const mobile = phone.replace(/\D/g, '')
  const from = process.env.ESKIZ_FROM || '4546'
  const template =
    process.env.ESKIZ_MESSAGE_TEMPLATE ||
    'Voha tasdiqlash kodi: {code}'
  const message = template.replace('{code}', code)

  const body = new URLSearchParams()
  body.set('mobile_phone', mobile)
  body.set('message', message)
  body.set('from', from)

  const res = await fetch(`${ESKIZ_BASE}/message/sms/send`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/x-www-form-urlencoded',
    },
    body,
  })

  const data = await res.json().catch(() => ({}))
  if (!res.ok || data?.status === 'error') {
    // Token eskirgan bo‘lsa — qayta login
    if (res.status === 401) {
      cachedToken = null
      tokenExpiresAt = 0
      return sendOtpSms(phone, code)
    }
    throw new Error(data?.message || 'Eskiz SMS yuborilmadi')
  }

  return data
}
