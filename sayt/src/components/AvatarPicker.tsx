import { useId, useRef, useState } from 'react'

interface AvatarPickerProps {
  preview: string | null
  onChange: (file: File | null, preview: string | null) => void
}

export function AvatarPicker({ preview, onChange }: AvatarPickerProps) {
  const id = useId()
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  function applyFile(file: File | null) {
    if (!file) {
      onChange(null, null)
      return
    }
    if (!file.type.startsWith('image/')) return
    const url = URL.createObjectURL(file)
    onChange(file, url)
  }

  return (
    <div className="avatar-picker">
      <button
        type="button"
        className={`avatar-drop${dragging ? ' is-dragging' : ''}${preview ? ' has-image' : ''}`}
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragging(false)
          const file = e.dataTransfer.files?.[0] ?? null
          applyFile(file)
        }}
        aria-label="Profil rasmini tanlash"
      >
        {preview ? (
          <img src={preview} alt="Profil ko'rinishi" />
        ) : (
          <span className="avatar-placeholder">
            <span className="avatar-plus">+</span>
            <span>Rasm (ixtiyoriy)</span>
          </span>
        )}
      </button>

      <input
        id={id}
        ref={inputRef}
        type="file"
        accept="image/*"
        className="sr-only"
        onChange={(e) => applyFile(e.target.files?.[0] ?? null)}
      />

      {preview && (
        <button
          type="button"
          className="text-btn"
          onClick={() => {
            if (inputRef.current) inputRef.current.value = ''
            onChange(null, null)
          }}
        >
          Rasmni olib tashlash
        </button>
      )}
    </div>
  )
}
