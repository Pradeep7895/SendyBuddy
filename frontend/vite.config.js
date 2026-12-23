import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { fileURLToPath } from 'node:url'

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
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
    host: 'localhost',
    strictPort: true,
    allowedHosts: ['localhost'],
    cors: false
  }
})

