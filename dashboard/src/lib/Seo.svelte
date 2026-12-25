<script lang="ts">
  import { page } from '$app/state';
  import { SITE, SITE_NAME } from './site.ts';

  let {
    title,
    description,
    path,
    card,
    jsonLd = []
  }: {
    title: string;
    description: string;
    path?: string;
    card?: { image: string; alt: string };
    jsonLd?: object[];
  } = $props();

  // `path` names the canonical page when two addresses show the same one.
  const url = $derived(SITE + (path ?? (page.url.pathname.replace(/\/$/, '') || '/')));
  const image = $derived(SITE + (card?.image ?? '/og.png'));
  const imageAlt = $derived(card?.alt ?? SITE_NAME + ': can AI models build better game bots?');
  // "<" is escaped so no value can close the script element early.
  const ld = $derived(
    jsonLd.length
      ? '<script type="application/ld+json">' +
          JSON.stringify({ '@context': 'https://schema.org', '@graph': jsonLd }).replace(
            /</g,
            '\\u003c'
          ) +
          '</' +
          'script>'
      : ''
  );
</script>

<svelte:head>
  <title>{title}</title>
  <meta name="description" content={description} />
  <link rel="canonical" href={url} />
  <meta property="og:type" content="website" />
  <meta property="og:site_name" content={SITE_NAME} />
  <meta property="og:title" content={title} />
  <meta property="og:description" content={description} />
  <meta property="og:url" content={url} />
  <meta property="og:image" content={image} />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta property="og:image:alt" content={imageAlt} />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content={title} />
  <meta name="twitter:description" content={description} />
  <meta name="twitter:image" content={image} />
  <meta name="twitter:image:alt" content={imageAlt} />
  <!-- eslint-disable-next-line svelte/no-at-html-tags -->
  {@html ld}
</svelte:head>
