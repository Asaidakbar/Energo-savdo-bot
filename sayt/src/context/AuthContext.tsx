import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { createDefaultAvatar } from '../lib/defaultAvatar'
import { OTP_TTL_MS } from '../lib/otp'
import { isValidUzPhone, normalizePhone } from '../lib/phone'
import { apiSendOtp, apiVerifyOtp } from '../lib/smsApi'
import {
  clearPending,
  clearSession,
  createSession,
  findUserByPhone,
  getUserById,
  loadPending,
  loadSession,
  savePending,
  upsertUser,
} from '../lib/storage'
import type { PendingAuth, Screen, User } from '../types'

interface RegisterInput {
  firstName: string
  lastName: string
  phone: string
  avatarFile?: File | null
}

interface ProfileUpdateInput {
  firstName: string
  lastName: string
  avatarFile?: File | null
  avatarDataUrl?: string | null
  resetAvatarToDefault?: boolean
}

export interface SmsNotice {
  demo: boolean
  code?: string
}

interface AuthContextValue {
  user: User | null
  screen: Screen
  pending: PendingAuth | null
  lastSentCode: string | null
  smsToast: SmsNotice | null
  error: string | null
  clearError: () => void
  dismissSmsToast: () => void
  goTo: (screen: Screen) => void
  startRegister: (input: RegisterInput) => Promise<void>
  startLogin: (phone: string) => Promise<void>
  verifyCode: (code: string) => Promise<boolean>
  resendCode: () => Promise<void>
  updateProfile: (input: ProfileUpdateInput) => Promise<boolean>
  startPhoneChange: (phone: string) => Promise<boolean>
  cancelPhoneChange: () => void
  logout: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

function uid(): string {
  return crypto.randomUUID()
}

async function fileToDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(file)
  })
}

function resolveInitialScreen(): {
  screen: Screen
  user: User | null
  pending: PendingAuth | null
} {
  const session = loadSession()
  const pending = loadPending()

  if (session) {
    const existing = getUserById(session.userId)
    if (existing) {
      // Hozircha joriy foydalanuvchi admin qilinadi
      const adminUser: User = existing.isAdmin
        ? existing
        : { ...existing, isAdmin: true }
      if (!existing.isAdmin) upsertUser(adminUser)

      if (pending?.mode === 'phone-change' && pending.userId === adminUser.id) {
        return { screen: 'home', user: adminUser, pending }
      }
      if (pending) clearPending()
      return { screen: 'home', user: adminUser, pending: null }
    }
    clearSession()
  }

  if (pending && pending.mode !== 'phone-change') {
    return { screen: 'verify', user: null, pending }
  }

  if (pending?.mode === 'phone-change') clearPending()

  return { screen: 'register', user: null, pending: null }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const initial = resolveInitialScreen()
  const [user, setUser] = useState<User | null>(initial.user)
  const [screen, setScreen] = useState<Screen>(initial.screen)
  const [pending, setPending] = useState<PendingAuth | null>(initial.pending)
  const [lastSentCode, setLastSentCode] = useState<string | null>(null)
  const [smsToast, setSmsToast] = useState<SmsNotice | null>(null)
  const [error, setError] = useState<string | null>(null)

  const clearError = useCallback(() => setError(null), [])
  const dismissSmsToast = useCallback(() => setSmsToast(null), [])
  const goTo = useCallback((next: Screen) => {
    setError(null)
    setScreen(next)
  }, [])

  const requestOtp = useCallback(async (phone: string): Promise<boolean> => {
    const result = await apiSendOtp(phone)
    if (!result.ok) {
      setError(result.error || 'SMS yuborilmadi.')
      return false
    }

    if (result.demo && result.demoCode) {
      setLastSentCode(result.demoCode)
      setSmsToast({ demo: true, code: result.demoCode })
      console.info(`[DEMO SMS] ${phone} ← ${result.demoCode}`)
    } else {
      setLastSentCode(null)
      setSmsToast({ demo: false })
    }
    return true
  }, [])

  const startRegister = useCallback(
    async (input: RegisterInput) => {
      setError(null)
      const phone = normalizePhone(input.phone)
      const firstName = input.firstName.trim()
      const lastName = input.lastName.trim()

      if (!firstName || !lastName) {
        setError("Ism va familiyani to'ldiring.")
        return
      }
      if (!isValidUzPhone(phone)) {
        setError("Telefon raqam noto'g'ri yoki operator kodi qo'llab-quvvatlanmaydi.")
        return
      }
      if (findUserByPhone(phone)) {
        setError("Bu raqam allaqachon ro'yxatdan o'tgan. Kirish bo'limidan foydalaning.")
        return
      }

      let avatar = createDefaultAvatar(firstName, lastName)
      if (input.avatarFile) {
        avatar = await fileToDataUrl(input.avatarFile)
      }

      const sent = await requestOtp(phone)
      if (!sent) return

      const nextPending: PendingAuth = {
        mode: 'register',
        phone,
        code: '',
        expiresAt: Date.now() + OTP_TTL_MS,
        draft: { firstName, lastName, avatar },
      }

      savePending(nextPending)
      setPending(nextPending)
      setScreen('verify')
    },
    [requestOtp],
  )

  const startLogin = useCallback(
    async (rawPhone: string) => {
      setError(null)
      const phone = normalizePhone(rawPhone)

      if (!isValidUzPhone(phone)) {
        setError("Telefon raqam noto'g'ri yoki operator kodi qo'llab-quvvatlanmaydi.")
        return
      }

      const existing = findUserByPhone(phone)
      if (!existing) {
        setError("Bu raqam topilmadi. Avval ro'yxatdan o'ting.")
        return
      }

      const sent = await requestOtp(phone)
      if (!sent) return

      const nextPending: PendingAuth = {
        mode: 'login',
        phone,
        code: '',
        expiresAt: Date.now() + OTP_TTL_MS,
      }

      savePending(nextPending)
      setPending(nextPending)
      setScreen('verify')
    },
    [requestOtp],
  )

  const updateProfile = useCallback(async (input: ProfileUpdateInput) => {
    setError(null)
    if (!user) return false

    const firstName = input.firstName.trim()
    const lastName = input.lastName.trim()
    if (!firstName || !lastName) {
      setError("Ism va familiyani to'ldiring.")
      return false
    }

    let avatar = user.avatar
    if (input.resetAvatarToDefault) {
      avatar = createDefaultAvatar(firstName, lastName)
    } else if (input.avatarFile) {
      avatar = await fileToDataUrl(input.avatarFile)
    } else if (input.avatarDataUrl) {
      avatar = input.avatarDataUrl
    } else if (
      user.avatar.startsWith('data:image/svg+xml') &&
      (firstName !== user.firstName || lastName !== user.lastName)
    ) {
      avatar = createDefaultAvatar(firstName, lastName)
    }

    const nextUser: User = { ...user, firstName, lastName, avatar }
    upsertUser(nextUser)
    setUser(nextUser)
    return true
  }, [user])

  const startPhoneChange = useCallback(
    async (rawPhone: string) => {
      setError(null)
      if (!user) return false

      const phone = normalizePhone(rawPhone)
      if (!isValidUzPhone(phone)) {
        setError("Telefon raqam noto'g'ri yoki operator kodi qo'llab-quvvatlanmaydi.")
        return false
      }

      if (phone === user.phone) return true

      const taken = findUserByPhone(phone)
      if (taken && taken.id !== user.id) {
        setError("Bu raqam boshqa akkauntga biriktirilgan.")
        return false
      }

      const sent = await requestOtp(phone)
      if (!sent) return false

      const nextPending: PendingAuth = {
        mode: 'phone-change',
        phone,
        code: '',
        expiresAt: Date.now() + OTP_TTL_MS,
        userId: user.id,
      }

      savePending(nextPending)
      setPending(nextPending)
      return true
    },
    [requestOtp, user],
  )

  const cancelPhoneChange = useCallback(() => {
    if (pending?.mode === 'phone-change') {
      clearPending()
      setPending(null)
      setLastSentCode(null)
      setSmsToast(null)
      setError(null)
    }
  }, [pending])

  const resendCode = useCallback(async () => {
    if (!pending) return
    setError(null)
    const sent = await requestOtp(pending.phone)
    if (!sent) return

    const nextPending: PendingAuth = {
      ...pending,
      code: '',
      expiresAt: Date.now() + OTP_TTL_MS,
    }
    savePending(nextPending)
    setPending(nextPending)
  }, [pending, requestOtp])

  const verifyCode = useCallback(
    async (rawCode: string) => {
      setError(null)
      if (!pending) {
        setError('Tasdiqlash muddati tugagan. Qaytadan boshlang.')
        setScreen('register')
        return false
      }

      const code = rawCode.replace(/\D/g, '')
      const verified = await apiVerifyOtp(pending.phone, code)

      if (!verified.ok) {
        setError(verified.error || "Kod noto'g'ri. Yangi kod yuborildi.")
        await resendCode()
        return false
      }

      if (pending.mode === 'phone-change') {
        const current = user ?? (pending.userId ? getUserById(pending.userId) : undefined)
        if (!current) {
          setError('Foydalanuvchi topilmadi.')
          clearPending()
          setPending(null)
          return false
        }

        const nextUser: User = { ...current, phone: pending.phone }
        upsertUser(nextUser)
        createSession(nextUser.id)
        clearPending()
        setPending(null)
        setLastSentCode(null)
        setSmsToast(null)
        setUser(nextUser)
        setScreen('home')
        return true
      }

      let nextUser: User

      if (pending.mode === 'register') {
        if (!pending.draft) {
          setError("Ro'yxatdan o'tish ma'lumotlari yo'qoldi. Qaytadan boshlang.")
          clearPending()
          setPending(null)
          setScreen('register')
          return false
        }

        nextUser = {
          id: uid(),
          firstName: pending.draft.firstName,
          lastName: pending.draft.lastName,
          phone: pending.phone,
          avatar: pending.draft.avatar,
          createdAt: new Date().toISOString(),
          isAdmin: true,
        }
        upsertUser(nextUser)
      } else {
        const existing = findUserByPhone(pending.phone)
        if (!existing) {
          setError('Foydalanuvchi topilmadi.')
          clearPending()
          setPending(null)
          setScreen('login')
          return false
        }
        nextUser = existing.isAdmin ? existing : { ...existing, isAdmin: true }
        if (!existing.isAdmin) upsertUser(nextUser)
      }

      createSession(nextUser.id)
      clearPending()
      setPending(null)
      setLastSentCode(null)
      setSmsToast(null)
      setUser(nextUser)
      setScreen('home')
      return true
    },
    [pending, resendCode, user],
  )

  const logout = useCallback(() => {
    clearSession()
    clearPending()
    setUser(null)
    setPending(null)
    setLastSentCode(null)
    setSmsToast(null)
    setScreen('login')
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      screen,
      pending,
      lastSentCode,
      smsToast,
      error,
      clearError,
      dismissSmsToast,
      goTo,
      startRegister,
      startLogin,
      verifyCode,
      resendCode,
      updateProfile,
      startPhoneChange,
      cancelPhoneChange,
      logout,
    }),
    [
      user,
      screen,
      pending,
      lastSentCode,
      smsToast,
      error,
      clearError,
      dismissSmsToast,
      goTo,
      startRegister,
      startLogin,
      verifyCode,
      resendCode,
      updateProfile,
      startPhoneChange,
      cancelPhoneChange,
      logout,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
