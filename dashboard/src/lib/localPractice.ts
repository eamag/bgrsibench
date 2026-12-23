import { dev } from '$app/env';
export async function probe(url: string, header: string) {
  if (!dev) return false;
  try {
    const response = await fetch(url, { method: 'HEAD', cache: 'no-store' });
    return response.ok && response.headers.get(header) === 'available';
  } catch {
    return false;
  }
}

export async function hasHarmoniesPort(id: string) {
  if (!dev) return false;
  return (
    (await probe('/_local/bots/' + id + '.wasm', 'X-Bot-Local')) ||
    (id === 'gemini_helium' && (await probe('/_local/bots/helium_v5.wasm', 'X-Bot-Local')))
  );
}
