<script lang="ts">
  import mistral from '@lobehub/icons-static-svg/icons/mistral-color.svg';
  import deepseek from '@lobehub/icons-static-svg/icons/deepseek-color.svg';
  import zai from '@lobehub/icons-static-svg/icons/zai.svg';
  import hy from '@lobehub/icons-static-svg/icons/hunyuan-color.svg';
  import gpt from '@lobehub/icons-static-svg/icons/openai.svg';
  import gemini from '@lobehub/icons-static-svg/icons/gemini-color.svg';
  import claude from '@lobehub/icons-static-svg/icons/claude-color.svg';
  import nvidia from '@lobehub/icons-static-svg/icons/nvidia-color.svg';
  let { name, size = 24 }: { name: string; size?: number } = $props();
  const mono = [zai, gpt];
  const brands = {
    Mistral: mistral,
    DeepSeek: deepseek,
    GLM: zai,
    Hy4: hy,
    GPT: gpt,
    Claude: claude,
    Gemini: gemini,
    Nemotron: nvidia
  };
  let src = $derived(Object.entries(brands).find(([prefix]) => name.startsWith(prefix))?.[1]);
</script>

{#if src}
  <img class:mono={mono.includes(src)} {src} alt="" width={size} height={size} />
{:else}
  <span style:width={size + 'px'} aria-hidden="true">{name[0]}</span>
{/if}

<style>
  img,
  span {
    flex: none;
  }
  @media (prefers-color-scheme: dark) {
    .mono {
      filter: invert(1);
    }
  }
  span {
    text-align: center;
  }
</style>
