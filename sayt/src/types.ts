export type AuthMode = 'register' | 'login' | 'phone-change'

export interface User {
  id: string
  firstName: string
  lastName: string
  phone: string
  avatar: string
  createdAt: string
  /** Hozircha admin — keyin rollar bilan cheklanadi */
  isAdmin?: boolean
}

export type DecisionCategory = 'president' | 'cabinet' | 'energo'

export interface Decision {
  id: string
  title: string
  /** Masalan: Тошкент ш., 2024 йил 31 май, 319-сон */
  meta: string
  category: DecisionCategory
  /** Word dan olingan HTML */
  contentHtml: string
  fileName?: string
  createdAt: string
  createdBy: string
}


export interface Session {
  userId: string
  createdAt: string
  expiresAt: string
}

export interface PendingAuth {
  mode: AuthMode
  phone: string
  code: string
  expiresAt: number
  userId?: string
  draft?: {
    firstName: string
    lastName: string
    avatar: string
  }
}

export type Screen = 'register' | 'login' | 'verify' | 'home'
