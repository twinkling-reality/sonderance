import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const apiOrigin = process.env.SONDERANCE_API_ORIGIN || 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: apiOrigin,
        changeOrigin: true,
      },
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (
            id.includes('node_modules/react/') ||
            id.includes('node_modules/react-dom/') ||
            id.includes('node_modules/scheduler/')
          ) {
            return 'react-vendor'
          }
          if (
            id.includes('/src/components/atlas/') ||
            id.includes('/src/data/worldAtlasGeometry') ||
            id.includes('/src/data/inquiryGeoIndex')
          ) {
            return 'spatial-atlas'
          }
          if (
            id.includes('/src/data/usAlbersStates') ||
            id.includes('/src/components/charts/AlbersSpatialMapChart')
          ) {
            return 'albers-cartography'
          }
          if (id.includes('/src/components/charts/')) {
            return 'charts-quantitative'
          }
          return undefined
        },
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: './src/test/setup.ts',
    exclude: ['e2e/**', 'node_modules/**'],
  },
})
