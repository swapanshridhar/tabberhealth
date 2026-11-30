import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath, URL } from 'node:url';

// The API the dev server proxies to; override with TABBERHEALTH_API=http://host:port.
const API = process.env.TABBERHEALTH_API ?? 'http://127.0.0.1:8080';

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: {
    port: 5173,
    proxy: { '/api': { target: API, changeOrigin: false } },
  },
  preview: {
    proxy: { '/api': { target: API, changeOrigin: false } },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    assetsDir: 'assets',
    target: 'es2021',
    sourcemap: false,
    // Vite 8 bundles with Rolldown, which dropped the object form of manualChunks.
    // The same three vendor chunks, as codeSplitting groups matched on the module path.
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            { name: 'react', test: /[\\/]node_modules[\\/](react|react-dom|react-router|react-router-dom|scheduler|cookie|set-cookie-parser)[\\/]/ },
            { name: 'query', test: /[\\/]node_modules[\\/]@tanstack[\\/]/ },
            { name: 'd3', test: /[\\/]node_modules[\\/](d3-[a-z-]+|internmap)[\\/]/ },
          ],
        },
      },
    },
  },
});
