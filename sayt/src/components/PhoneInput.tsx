interface PhoneInputProps {
  value: string
  onChange: (value: string) => void
  id?: string
  required?: boolean
  disabled?: boolean
  placeholder?: string
  className?: string
}

import { formatPhoneInput } from '../lib/phone'

export function PhoneInput({
  value,
  onChange,
  id,
  required,
  disabled,
  placeholder = '+998 90 124 66 13',
  className,
}: PhoneInputProps) {
  return (
    <input
      id={id}
      className={className}
      type="tel"
      inputMode="numeric"
      autoComplete="tel"
      value={value}
      disabled={disabled}
      required={required}
      placeholder={placeholder}
      onChange={(e) => onChange(formatPhoneInput(e.target.value))}
      onFocus={() => {
        if (!value || value === '+998') {
          onChange('+998 ')
        }
      }}
      onBlur={() => {
        if (value === '+998 ' || value === '+998') {
          onChange('+998')
        }
      }}
    />
  )
}
