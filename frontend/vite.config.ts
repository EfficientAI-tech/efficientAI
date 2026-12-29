import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import fs from 'fs'
import path from 'path'

const enterpriseDir = path.resolve(__dirname, './src/enterprise')
const isEnterpriseUi = fs.existsSync(enterpriseDir)
const enterpriseAlias = isEnterpriseUi
  ? enterpriseDir
  : path.resolve(__dirname, './src/_fallbacks/enterprise')

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  define: {
    'import.meta.env.VITE_IS_ENTERPRISE': JSON.stringify(isEnterpriseUi),
  },
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
      '@enterprise': enterpriseAlias,
    },
    extensions: ['.js', '.jsx', '.ts', '.tsx', '.json'],
    conditions: ['import', 'module', 'browser', 'default'],
  },
  optimizeDeps: {
    include: ['country-flag-icons/react/3x2'],
  },
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    assetsDir: 'assets',
    base: '/',
  },
  test: {
    environment: 'node',
  },
})
