import { useEffect, useRef, useState, type KeyboardEvent } from 'react'

interface OtpInputProps {
  length?: number
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  autoFocus?: boolean
}

export function OtpInput({
  length = 6,
  value,
  onChange,
  disabled,
  autoFocus,
}: OtpInputProps) {
  const inputsRef = useRef<Array<HTMLInputElement | null>>([])
  const [focused, setFocused] = useState(0)

  useEffect(() => {
    if (autoFocus) inputsRef.current[0]?.focus()
  }, [autoFocus])

  const digits = Array.from({ length }, (_, i) => value[i] ?? '')

  function setDigit(index: number, char: string) {
    const next = digits.slice()
    next[index] = char
    onChange(next.join('').slice(0, length))
  }

  function handleChange(index: number, raw: string) {
    const cleaned = raw.replace(/\D/g, '')
    if (!cleaned) {
      setDigit(index, '')
      return
    }

    if (cleaned.length > 1) {
      const merged = (value.slice(0, index) + cleaned).slice(0, length)
      onChange(merged)
      const focusAt = Math.min(merged.length, length - 1)
      inputsRef.current[focusAt]?.focus()
      setFocused(focusAt)
      return
    }

    setDigit(index, cleaned)
    if (index < length - 1) {
      inputsRef.current[index + 1]?.focus()
      setFocused(index + 1)
    }
  }

  function handleKeyDown(index: number, e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Backspace' && !digits[index] && index > 0) {
      inputsRef.current[index - 1]?.focus()
      setFocused(index - 1)
      setDigit(index - 1, '')
      e.preventDefault()
    }
    if (e.key === 'ArrowLeft' && index > 0) {
      inputsRef.current[index - 1]?.focus()
      setFocused(index - 1)
    }
    if (e.key === 'ArrowRight' && index < length - 1) {
      inputsRef.current[index + 1]?.focus()
      setFocused(index + 1)
    }
  }

  return (
    <div className="otp-row" role="group" aria-label="Tasdiqlash kodi">
      {digits.map((digit, index) => (
        <input
          key={index}
          ref={(el) => {
            inputsRef.current[index] = el
          }}
          className={`otp-cell${focused === index ? ' is-focused' : ''}`}
          inputMode="numeric"
          autoComplete={index === 0 ? 'one-time-code' : 'off'}
          maxLength={6}
          value={digit}
          disabled={disabled}
          onFocus={() => setFocused(index)}
          onChange={(e) => handleChange(index, e.target.value)}
          onKeyDown={(e) => handleKeyDown(index, e)}
          aria-label={`${index + 1}-raqam`}
        />
      ))}
    </div>
  )
}
