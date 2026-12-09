import react from '@vitejs/plugin-react'
import basicSsl from '@vitejs/plugin-basic-ssl'
import { defineConfig } from 'vite'

// https://vite.dev/config/
// `npm run dev:https` serves the app on https://localhost:5173 (needed for Meta / Facebook Login,
// which only accepts HTTPS redirect URLs). `npm run dev` stays on plain http.
export default defineConfig(({ mode }) => {
  const apiTarget = process.env.VITE_API_TARGET || 'http://127.0.0.1:8000';
  return {
    plugins: [react(), ...(mode === 'https' ? [basicSsl()] : [])],
    server: {
      host: true,
      port: 5173,
      proxy: {
        '/api': {
          target: apiTarget,
          changeOrigin: true,
        },
        '/media': {
          target: apiTarget,
          changeOrigin: true,
        },
      },
    },
  };
})
