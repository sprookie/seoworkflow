import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const srcPath = new URL('./src', import.meta.url).pathname
const normalizedSrcPath = srcPath.match(/^\/[A-Za-z]:\//) ? srcPath.slice(1) : srcPath

const imagesTarget = process.env.VITE_PROXY_TARGET || 'http://127.0.0.1:8001'
const socialTarget = process.env.VITE_SOCIAL_PROXY_TARGET || imagesTarget

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": normalizedSrcPath,
    },
  },
  server: {
    allowedHosts: ['snapop.ai', 'www.snapop.ai'],
    host: true,
    proxy: {
      '/api/social': {
        target: socialTarget,
        changeOrigin: true
      },
      '/api/images': {
        target: imagesTarget,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api\/images/, '')
      }
    }
  },
  preview: {
    allowedHosts: ['snapop.ai', 'www.snapop.ai'],
    host: true
  }
})
