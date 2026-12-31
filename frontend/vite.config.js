import { readFileSync } from 'node:fs'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// `npm run preview` serves the build with the same security headers as Vercel.
const vercel = JSON.parse(readFileSync(new URL('../vercel.json', import.meta.url), 'utf-8'))
const headers = Object.fromEntries(vercel.headers[0].headers.map((h) => [h.key, h.value]))

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true, proxy: { '/api': 'http://127.0.0.1:8000' } },
  preview: { port: 4173, strictPort: true, headers },
  test: { environment: 'jsdom', restoreMocks: true },
})
