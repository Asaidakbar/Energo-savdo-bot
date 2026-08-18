import type { ReactNode } from 'react'

interface AuthShellProps {
  children: ReactNode
  eyebrow?: string
  title: string
  subtitle?: string
}

export function AuthShell({ children, eyebrow = 'Voha', title, subtitle }: AuthShellProps) {
  return (
    <div className="auth-stage">
      <div className="auth-atmosphere" aria-hidden="true">
        <div className="orb orb-a" />
        <div className="orb orb-b" />
        <div className="grain" />
      </div>

      <main className="auth-panel">
        <header className="auth-header">
          <p className="brand">{eyebrow}</p>
          <h1>{title}</h1>
          {subtitle ? <p className="lede">{subtitle}</p> : null}
        </header>
        {children}
      </main>
    </div>
  )
}
