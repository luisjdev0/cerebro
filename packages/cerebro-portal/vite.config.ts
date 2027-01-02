import { resolve } from 'node:path';
import { defineConfig, loadEnv, type Connect, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { version } from './package.json';

// The documentation site is a second page: in dev and preview, as in nginx.conf, /docs/* is docs.html.
const docsRewrite: Connect.NextHandleFunction = (req, _res, next) => {
  const match = /^\/docs(?:\/[^?.]*)?(\?.*)?$/.exec(req.url ?? '');
  if (match) req.url = `/docs.html${match[1] ?? ''}`;
  next();
};
const docsSite: Plugin = {
  name: 'cerebro-docs-site',
  configureServer: (server) => void server.middlewares.use(docsRewrite),
  configurePreviewServer: (server) => void server.middlewares.use(docsRewrite),
};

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
    plugins: [react(), tailwindcss(), docsSite],
    build: { rollupOptions: { input: { portal: resolve(import.meta.dirname, 'index.html'), docs: resolve(import.meta.dirname, 'docs.html') } } },
    // The cerebro release this portal belongs to; version.test.ts keeps package.json on it.
    define: { __CEREBRO_VERSION__: JSON.stringify(version) },
    server: { proxy, allowedHosts: true },
  };
});
