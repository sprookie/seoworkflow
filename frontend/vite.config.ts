import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const srcPath = new URL('./src', import.meta.url).pathname
const normalizedSrcPath = srcPath.match(/^\/[A-Za-z]:\//) ? srcPath.slice(1) : srcPath

const langgraphTarget = process.env.VITE_LANGGRAPH_TARGET || 'http://127.0.0.1:8123'
const imagesTarget = process.env.VITE_PROXY_TARGET || 'http://127.0.0.1:8001'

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
      '/api/langgraph': {
        target: langgraphTarget,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api\/langgraph/, '')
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
