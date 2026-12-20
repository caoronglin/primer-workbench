import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { readFileSync } from 'node:fs'
import path from 'node:path'

const pkg = JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf8'))

/**
 * Vendor chunk assignment.
 *
 * Vite 8 builds with Rolldown, which removed the object form of
 * `output.manualChunks` and deprecated the function form in favour of
 * `output.codeSplitting.groups`. The group below keeps the previous chunk
 * layout: the same `includes()` probes, in the same priority order, decide
 * which vendor chunk a module lands in.
 */
function vendorChunkName(moduleId) {
  if (!moduleId.includes('node_modules')) return null
  if (
    moduleId.includes('react/') ||
    moduleId.includes('react-dom/') ||
    moduleId.includes('scheduler/') ||
    moduleId.includes('react-is/')
  ) {
    return 'react-vendor'
  }
  if (moduleId.includes('@tanstack/')) {
    return 'tanstack'
  }
  if (moduleId.includes('react-hook-form') || moduleId.includes('zod')) {
    return 'forms'
  }
  if (moduleId.includes('lucide-react')) {
    return 'icons'
  }
  return 'vendor'
}

export default defineConfig({
  // 门户同源入口：Nginx /apps/primer/ 会剥掉前缀转发到 18097。
  base: process.env.VITE_BASE || './',
  plugins: [react(), tailwindcss()],
  define: {
    // Single runtime source for the app-shell version strings.
    __APP_VERSION__: JSON.stringify(pkg.version),
  },
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    // Keep Vite's canonical artifact in frontend/dist. Release carriers copy
    // this exact directory into primer3/web_assets when embedding the SPA.
    outDir: '../web/dist',
    emptyOutDir: true,
    sourcemap: false,
    rolldownOptions: {
      output: {
        // Put all hashed assets in assets/ subdirectory
        assetFileNames: 'assets/[name]-[hash][extname]',
        chunkFileNames: 'assets/[name]-[hash].js',
        entryFileNames: 'assets/[name]-[hash].js',
        codeSplitting: {
          groups: [
            {
              name: vendorChunkName,
              // A module the probe rejects stays out of every vendor group.
              test: (moduleId) => moduleId.includes('node_modules'),
            },
          ],
        },
      },
    },
  },
})
