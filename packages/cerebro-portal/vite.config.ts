import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { version } from './package.json';

// In dev the portal talks to a real gateway: set VITE_GATEWAY_URL (e.g. the test
// server's http://192.168.0.101:8090). In production the portal is served by the
// gateway itself, so every API call is same-origin and no proxy is needed.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  const target = env.VITE_GATEWAY_URL;
  const proxy = target
    ? Object.fromEntries(
        ['/api', '/mcp'].map((p) => [p, { target, changeOrigin: true }]),
      )
    : undefined;
  return {
    plugins: [react(), tailwindcss()],
    // The cerebro release this portal belongs to; version.test.ts keeps package.json on it.
    define: { __CEREBRO_VERSION__: JSON.stringify(version) },
    server: { proxy, allowedHosts: true },
  };
});
