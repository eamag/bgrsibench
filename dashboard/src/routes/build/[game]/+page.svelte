<script lang="ts">
  import type { PageProps } from './$types';
  import Challenge from '../Challenge.svelte';

  let { data }: PageProps = $props();
</script>

<Challenge game={data.game} />
