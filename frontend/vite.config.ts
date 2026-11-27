import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'TRIALS_')
  const proxy = { '/api/v1': env.TRIALS_API_URL || 'http://127.0.0.1:8000' }
  return {
    plugins: [react()],
    server: { proxy, fs: { allow: [fileURLToPath(new URL('..', import.meta.url))] } },
    preview: { proxy },
    build: {
      rolldownOptions: {
        output: {
          codeSplitting: { groups: [{ name: 'chart-renderer', test: /[\/]zrender[\/]/ }] },
        },
      },
    },
  }
})
