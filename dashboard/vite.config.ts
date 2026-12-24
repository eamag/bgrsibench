import adapter from '@sveltejs/adapter-cloudflare';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';
import { practice } from './scripts/practice.ts';

export default defineConfig({
  build: {
    // Keep light-dark() as written. The rewrite for older browsers ignores a nested color-scheme.
    cssTarget: ['chrome123', 'edge123', 'firefox120', 'safari17.5']
  },
  plugins: [
    practice(),
    sveltekit({
      adapter: adapter({ worker: false, platformProxy: { remoteBindings: false } })
    })
  ]
});
