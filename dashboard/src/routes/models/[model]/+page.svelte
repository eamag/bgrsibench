<script lang="ts">
  import type { PageProps } from './$types';
  import CombinedModel from '#lib/CombinedModel.svelte';
  let { data }: PageProps = $props();
</script>

<CombinedModel entry={data.model} setup={data.setup} />
