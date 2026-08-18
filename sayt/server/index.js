import express from 'express'
import cors from 'cors'
import dotenv from 'dotenv'
import { sendOtpSms } from './sms.js'
import { createAndStoreOtp, verifyStoredOtp } from './otpStore.js'

dotenv.config()

const app = express()
const PORT = Number(process.env.PORT || 3001)

app.use(cors())
app.use(express.json())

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

const UZ_PREFIXES = new Set([
  '20', '33', '50', '55', '66', '69', '70', '71', '77', '88', '90', '91', '93', '94', '95', '97', '98', '99',
])

function isValidUzMobile(phone) {
  if (!phone || !/^\+998\d{9}$/.test(phone)) return false
  const prefix = phone.slice(4, 6)
  return UZ_PREFIXES.has(prefix)
}

app.get('/api/health', (_req, res) => {
  res.json({
    ok: true,
    smsConfigured: Boolean(process.env.ESKIZ_EMAIL && process.env.ESKIZ_PASSWORD),
    demoMode: process.env.SMS_DEMO === '1' || !process.env.ESKIZ_EMAIL,
  })
})

app.post('/api/otp/send', async (req, res) => {
  try {
    const phone = normalizePhone(req.body?.phone)
    if (!phone || !isValidUzMobile(phone)) {
      return res.status(400).json({
        ok: false,
        error: "Telefon raqam noto'g'ri. +998 XX XXX XX XX formatida, amaldagi operator kodini kiriting.",
      })
    }

    const code = createAndStoreOtp(phone)
    const demoMode =
      process.env.SMS_DEMO === '1' ||
      !process.env.ESKIZ_EMAIL ||
      !process.env.ESKIZ_PASSWORD

    if (demoMode) {
      console.info(`[DEMO SMS] ${phone} ← ${code}`)
      return res.json({
        ok: true,
        demo: true,
        message: 'Demo rejim: SMS o‘rniga kod qaytarildi',
        demoCode: code,
      })
    }

    await sendOtpSms(phone, code)
    return res.json({
      ok: true,
      demo: false,
      message: 'SMS yuborildi',
    })
  } catch (err) {
    console.error('[OTP send]', err)
    return res.status(500).json({
      ok: false,
      error: err?.message || 'SMS yuborib bo‘lmadi. Keyinroq urinib ko‘ring.',
    })
  }
})

app.post('/api/otp/verify', (req, res) => {
  try {
    const phone = normalizePhone(req.body?.phone)
    const code = String(req.body?.code || '').replace(/\D/g, '')

    if (!phone || !isValidUzMobile(phone)) {
      return res.status(400).json({ ok: false, error: "Telefon raqam noto'g'ri." })
    }
    if (code.length !== 6) {
      return res.status(400).json({ ok: false, error: 'Kod 6 xonali bo‘lishi kerak.' })
    }

    const result = verifyStoredOtp(phone, code)
    if (!result.ok) {
      return res.status(400).json({
        ok: false,
        error: result.error,
        shouldResend: result.shouldResend === true,
      })
    }

    return res.json({ ok: true })
  } catch (err) {
    console.error('[OTP verify]', err)
    return res.status(500).json({ ok: false, error: 'Tekshirishda xatolik.' })
  }
})

const server = app.listen(PORT)

server.on('listening', () => {
  console.log(`Voha SMS API → http://localhost:${PORT}`)
  if (!process.env.ESKIZ_EMAIL || !process.env.ESKIZ_PASSWORD) {
    console.log('Eskiz sozlanmagan — DEMO rejim (kod konsol/toast da)')
  }
})

server.on('error', (err) => {
  if (err.code === 'EADDRINUSE') {
    console.error(`Port ${PORT} band. Avval: npm run kill-ports`)
  } else {
    console.error('SMS API xatosi:', err)
  }
  process.exit(1)
})

process.on('SIGINT', () => {
  server.close(() => process.exit(0))
})

process.on('SIGTERM', () => {
  server.close(() => process.exit(0))
})
