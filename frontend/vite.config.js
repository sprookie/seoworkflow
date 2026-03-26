import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
var srcPath = new URL('./src', import.meta.url).pathname;
var normalizedSrcPath = srcPath.match(/^\/[A-Za-z]:\//) ? srcPath.slice(1) : srcPath;
var langgraphTarget = process.env.VITE_LANGGRAPH_TARGET || 'http://127.0.0.1:8123';
var imagesTarget = process.env.VITE_PROXY_TARGET || 'http://127.0.0.1:8001';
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
                rewrite: function (path) { return path.replace(/^\/api\/langgraph/, ''); }
            },
            '/api/images': {
                target: imagesTarget,
                changeOrigin: true,
                rewrite: function (path) { return path.replace(/^\/api\/images/, ''); }
            }
        }
    },
    preview: {
        allowedHosts: ['snapop.ai', 'www.snapop.ai'],
        host: true
    }
});
