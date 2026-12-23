import adapter from '@sveltejs/adapter-cloudflare';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';
import { practice } from './scripts/practice.ts';

export default defineConfig({
  plugins: [
    practice(),
    sveltekit({
      adapter: adapter({ worker: false, platformProxy: { remoteBindings: false } })
    })
  ]
});
