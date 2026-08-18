import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { otpApiPlugin } from './server/viteOtpPlugin.js'

export default defineConfig({
  plugins: [react(), otpApiPlugin()],
  server: {
    port: 5173,
    strictPort: false,
  },
})
