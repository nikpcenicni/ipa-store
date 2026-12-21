/// <reference types="vitest" />
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const backend = 'http://localhost:8000';
// NOTE: /register (SPA page) must NOT be proxied; only the two exact backend subpaths (regex keys).

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': backend,
      '/auth': backend,
      '^/register/profile$': backend,
      '^/register/udid$': backend,
      '/manifest': backend,
      '/ipas': backend,
      '/metrics': backend,
    },
  },
  test: { environment: 'node' },
});
