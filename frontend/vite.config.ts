import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    proxy: {
      '/api/langgraph': {
        target: 'http://127.0.0.1:8123', // Use 127.0.0.1 instead of localhost for better Windows compatibility
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api\/langgraph/, '')
      },
      '/api/images': {
        target: 'http://127.0.0.1:8000', // Use 127.0.0.1
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api\/images/, '')
      }
    }
  }
})
