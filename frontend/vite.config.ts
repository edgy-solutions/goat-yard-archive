
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vitejs.dev/config/
export default defineConfig(({ isSsrBuild }) => ({
    plugins: [react()],
    // The prerender bundle needs none of public/ (the local scans alone are hundreds of MB).
    build: { copyPublicDir: !isSsrBuild },
    server: {
        host: '0.0.0.0', // Important for Docker bind
        proxy: {
            '/api': {
                target: 'http://localhost:8000',
                changeOrigin: true,
                secure: false,
            }
        }
    }
}))
