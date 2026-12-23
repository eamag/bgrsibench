// The local browser port only sees the legal final positions, never coaching scores.
type Policy = {
  memory: WebAssembly.Memory;
  input(): number;
  choose(count: number): number;
};

async function load(url: string) {
  const res = await fetch(url, { cache: 'no-store' });
  if (!res.ok || res.headers.get('X-Bot-Local') !== 'available') throw new Error('Missing bot');
  const module = await WebAssembly.compile(await res.arrayBuffer());
  if (WebAssembly.Module.imports(module).length) throw new Error('Unexpected bot imports');
  return (await WebAssembly.instantiate(module)).exports as unknown as Policy;
}

let bot: Policy | undefined;
self.onmessage = async ({ data }: MessageEvent<{ url: string; positions: number[][] }>) => {
  try {
    const { url, positions } = data;
    if (!positions.length || positions.length > 4096) throw new Error('Invalid move count');
    bot ??= await load(url);
    const input = new Int8Array(bot.memory.buffer, bot.input(), 26 * positions.length);
    for (const [i, position] of positions.entries()) {
      if (position.length !== 26) throw new Error('Invalid board');
      input.set(position, i * 26);
    }
    self.postMessage(bot.choose(positions.length));
  } catch {
    self.postMessage(-1);
  }
};
