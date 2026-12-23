import { onMount } from 'svelte';
import { page } from '$app/state';
import { goto } from '$app/navigation';

// Prerender the default view for every route. Read query parameters after
// hydration so shared URLs and Back restore the same controls on static hosting.
export function viewState() {
  let mounted = $state(false);
  onMount(() => {
    mounted = true;
  });
  const current = $derived(page.shallow?.url ?? page.url);
  const params = $derived(mounted ? current.searchParams : new URLSearchParams());
  return {
    get params() {
      return params;
    },
    update(changes: Record<string, string | null>, section?: string) {
      const url = new URL(current.href);
      for (const [key, value] of Object.entries(changes)) {
        if (value) url.searchParams.set(key, value);
        else url.searchParams.delete(key);
      }
      if (section !== undefined) url.hash = section;
      return goto(url, { replace: true, shallow: true, state: page.state });
    }
  };
}
