import dotenv from 'dotenv'
import { createAndStoreOtp, verifyStoredOtp } from './otpStore.js'
import { sendOtpSms } from './sms.js'

dotenv.config()

const UZ_PREFIXES = new Set([
  '20', '33', '50', '55', '66', '69', '70', '71', '77', '88', '90', '91', '93', '94', '95', '97', '98', '99',
])

function normalizePhone(input) {
  let digits = String(input || '').replace(/\D/g, '')
  if (digits.startsWith('8') && digits.length >= 10) {
    digits = `998${digits.slice(1)}`
  }
  if (!digits.startsWith('998')) {
    digits = `998${digits}`
  }
  digits = digits.slice(0, 12)
  return digits.length === 12 ? `+${digits}` : null
}

function isValidUzMobile(phone) {
  if (!phone || !/^\+998\d{9}$/.test(phone)) return false
  return UZ_PREFIXES.has(phone.slice(4, 6))
}

function readJson(req) {
  return new Promise((resolve, reject) => {
    const chunks = []
    req.on('data', (c) => chunks.push(c))
    req.on('end', () => {
      try {
        const raw = Buffer.concat(chunks).toString('utf8')
        resolve(raw ? JSON.parse(raw) : {})
      } catch (err) {
        reject(err)
      }
    })
    req.on('error', reject)
  })
}

function sendJson(res, status, data) {
  res.statusCode = status
  res.setHeader('Content-Type', 'application/json; charset=utf-8')
  res.end(JSON.stringify(data))
}

/**
 * Vite plugin — OTP API ni o‘sha Vite server ichida ishlatadi (alohida 3001 portsiz)
 */
export function otpApiPlugin() {
  return {
    name: 'voha-otp-api',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const url = req.url?.split('?')[0]
        if (!url?.startsWith('/api/')) return next()

        if (req.method === 'GET' && url === '/api/health') {
          return sendJson(res, 200, {
            ok: true,
            smsConfigured: Boolean(process.env.ESKIZ_EMAIL && process.env.ESKIZ_PASSWORD),
            demoMode: process.env.SMS_DEMO === '1' || !process.env.ESKIZ_EMAIL,
          })
        }

        if (req.method === 'POST' && url === '/api/otp/send') {
          try {
            const body = await readJson(req)
            const phone = normalizePhone(body?.phone)
            if (!phone || !isValidUzMobile(phone)) {
              return sendJson(res, 400, {
                ok: false,
                error:
                  "Telefon raqam noto'g'ri. +998 XX XXX XX XX formatida, amaldagi operator kodini kiriting.",
              })
            }

            const code = createAndStoreOtp(phone)
            const demoMode =
              process.env.SMS_DEMO === '1' ||
              !process.env.ESKIZ_EMAIL ||
              !process.env.ESKIZ_PASSWORD

            if (demoMode) {
              console.info(`[DEMO SMS] ${phone} ← ${code}`)
              return sendJson(res, 200, {
                ok: true,
                demo: true,
                message: 'Demo rejim: SMS o‘rniga kod qaytarildi',
                demoCode: code,
              })
            }

            await sendOtpSms(phone, code)
            return sendJson(res, 200, {
              ok: true,
              demo: false,
              message: 'SMS yuborildi',
            })
          } catch (err) {
            console.error('[OTP send]', err)
            return sendJson(res, 500, {
              ok: false,
              error: err?.message || 'SMS yuborib bo‘lmadi. Keyinroq urinib ko‘ring.',
            })
          }
        }

        if (req.method === 'POST' && url === '/api/otp/verify') {
          try {
            const body = await readJson(req)
            const phone = normalizePhone(body?.phone)
            const code = String(body?.code || '').replace(/\D/g, '')

            if (!phone || !isValidUzMobile(phone)) {
              return sendJson(res, 400, { ok: false, error: "Telefon raqam noto'g'ri." })
            }
            if (code.length !== 6) {
              return sendJson(res, 400, { ok: false, error: 'Kod 6 xonali bo‘lishi kerak.' })
            }

            const result = verifyStoredOtp(phone, code)
            if (!result.ok) {
              return sendJson(res, 400, {
                ok: false,
                error: result.error,
                shouldResend: result.shouldResend === true,
              })
            }

            return sendJson(res, 200, { ok: true })
          } catch (err) {
            console.error('[OTP verify]', err)
            return sendJson(res, 500, { ok: false, error: 'Tekshirishda xatolik.' })
          }
        }

        return next()
      })

      console.log('Voha OTP API → Vite /api (alohida 3001 kerak emas)')
      if (!process.env.ESKIZ_EMAIL || !process.env.ESKIZ_PASSWORD) {
        console.log('Eskiz sozlanmagan — DEMO rejim')
      }
    },
  }
}
