import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
var srcPath = new URL('./src', import.meta.url).pathname;
var normalizedSrcPath = srcPath.match(/^\/[A-Za-z]:\//) ? srcPath.slice(1) : srcPath;
export default defineConfig({
    plugins: [react()],
    resolve: {
        alias: {
            "@": normalizedSrcPath,
        },
    },
    server: {
        proxy: {
            '/api/langgraph': {
                target: 'http://127.0.0.1:8123', // Use 127.0.0.1 instead of localhost for better Windows compatibility
                changeOrigin: true,
                rewrite: function (path) { return path.replace(/^\/api\/langgraph/, ''); }
            },
            '/api/images': {
                target: 'http://127.0.0.1:8000', // Use 127.0.0.1
                changeOrigin: true,
                rewrite: function (path) { return path.replace(/^\/api\/images/, ''); }
            }
        }
    }
});
