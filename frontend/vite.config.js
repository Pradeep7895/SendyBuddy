import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { fileURLToPath } from 'node:url'

import { createHash } from 'node:crypto'

// Permit only the exact React refresh preamble in development.
const preamble = react.preambleCode.replace('__BASE__', '/')
const digest = createHash('sha256').update(preamble).digest('base64')
const headers = {
  'Content-Security-Policy': [
    "default-src 'none'", "script-src 'self' 'sha256-" + digest + "'",
    "style-src 'self' 'unsafe-inline'", "img-src 'self' data:", "font-src 'self'",
    "connect-src 'self' ws://localhost:5173", "base-uri 'none'", "form-action 'none'",
    "frame-ancestors 'none'", "object-src 'none'", "frame-src 'none'"
  ].join('; '),
  'Referrer-Policy': 'no-referrer',
  'X-Frame-Options': 'DENY',
  'X-Content-Type-Options': 'nosniff',
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
}

export default defineConfig({
  plugins: [react()],
  server: {
    headers,
    host: 'localhost',
    port: 5173,
    strictPort: true,
    allowedHosts: ['localhost'],
    cors: false,
    fs: {
      strict: 'extended',
      allow: [fileURLToPath(new URL('.', import.meta.url))],
      deny: [
        '.env', '.env.*', '*.{crt,pem,key,p12,pfx,cer,der}',
        '.npmrc', '.yarnrc.yml', '**/.git/**',
        'credentials.json*', 'token.pickle', '*.{db,sqlite,sqlite3}',
        '*.db-*', '*.sqlite-*', '*.sqlite3-*'
      ]
    },
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true
      },
      '/auth': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true
      }
    }
  },
  preview: {
    headers: {
      ...headers,
      'Content-Security-Policy': headers['Content-Security-Policy']
        .replace(" 'sha256-" + digest + "'", '')
        .replace(' ws://localhost:5173', ''),
    },
    host: 'localhost',
    strictPort: true,
    allowedHosts: ['localhost'],
    cors: false
  }
})

