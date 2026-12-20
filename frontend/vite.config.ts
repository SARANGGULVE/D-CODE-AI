import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The Python API (`uv run d-code-ai serve`) runs on :8100; the dev server forwards /api to it.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8100' },
  },
})
