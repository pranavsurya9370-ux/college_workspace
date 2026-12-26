import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const devProxyTarget = process.env.VITE_DEV_API_PROXY || 'http://127.0.0.1:5002'

export default defineConfig({
  base: process.env.VITE_BASE_PATH || '/',
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: devProxyTarget,
        changeOrigin: true,
      },
    },
  },
})
