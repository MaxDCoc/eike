import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// Nombres fijos: en producción Django les agrega la huella del contenido.
export default defineConfig({
  plugins: [react()],
  base: '/static/turnos/lista/',
  build: {
    outDir: '../turnos/static/turnos/lista',
    emptyOutDir: true,
    target: ['chrome100', 'safari15.4', 'firefox100'],
    rollupOptions: {
      input: { lista: 'src/main.tsx', sw: 'src/sw.ts' },
      output: { entryFileNames: '[name].js', assetFileNames: '[name][extname]' },
    },
  },
  test: { environment: 'node', setupFiles: ['fake-indexeddb/auto'] },
})
