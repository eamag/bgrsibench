<script lang="ts">
  let { game }: { game: string } = $props();
  const tiles = [
    [30, 50, '#68bca1', '#2d866e'],
    [65, 70, '#6ebad1', '#42839e'],
    [100, 50, '#f0bf6e', '#c88041'],
    [65, 30, '#67b28b', '#348563']
  ] as const;
</script>

<svg viewBox="0 0 130 100" aria-hidden="true">
  {#if game === 'harmonies'}
    {#each tiles as [x, y, top, edge]}
      <g transform="translate({x} {y})">
        <path d="M-22 0 0 12 22 0v8L0 21-22 8Z" fill={edge} />
        <path
          d="M-22 0-11-12h22L22 0 11 12h-22Z"
          fill={top}
          stroke="#ffffff8c"
          stroke-width="1.5"
        />
      </g>
    {/each}
    {#each [[28, 47, 0.68], [65, 28, 1], [99, 49, 0.55]] as [x, y, scale]}
      <g transform="translate({x} {y}) scale({scale})">
        <rect x="-2" y="-10" width="4" height="14" rx="2" fill="#754b31" />
        <path d="M0-31-10-14h4l-8 11H14L6-14h4Z" fill="#246751" />
        <path d="M0-31-10-14h4l-8 11H0Z" fill="#459568" />
      </g>
    {/each}
    <path
      d="M55 70q4-4 9 0t10 0"
      stroke="#eaf9ff"
      stroke-width="2"
      fill="none"
      stroke-linecap="round"
    />
  {:else if game === 'backgammon'}
    <g transform="rotate(-10 65 50)">
      <rect x="12" y="17" width="106" height="74" rx="6" fill="#564477" />
      <rect x="12" y="12" width="106" height="74" rx="6" fill="#8367af" />
      <rect x="17" y="17" width="96" height="64" rx="2" fill="#fff3de" />
      {#each Array(10) as _, i}
        <g transform="translate({18 + i * 9 + (i >= 5 ? 4 : 0)} 17)">
          <path d="M0 0h9L4.5 26Z" fill={i % 2 ? '#d99d75' : '#634980'} />
          <path d="M0 64h9L4.5 38Z" fill={i % 2 ? '#634980' : '#d99d75'} />
        </g>
      {/each}
      <path stroke="#8664aa" stroke-width="5" d="M65 16v66" />
      {#each [[23, 22, 3], [108, 22, 2], [59, 22, 4], [72, 76, 2], [108, 76, 3], [32, 76, 2]] as [x, y, n], i}
        {#each Array(n) as _, j}
          <circle
            cx={x}
            cy={y + (y > 50 ? -9 : 9) * j}
            r="4.3"
            fill={i % 2 ? '#fffaf2' : '#382a51'}
            stroke={i % 2 ? '#bc8d73' : '#271438'}
          />
        {/each}
      {/each}
    </g>
  {:else if game === 'dune'}
    <circle cx="78" cy="36" r="30" fill="#ffc36d" />
    <circle cx="35" cy="22" r="7" fill="#e9a75c" />
    <path d="M0 79 22 64 58 55 90 39 130 62V100H0Z" fill="#eab16b" />
    <path d="M36 68 53 40h5l2-12h4l2 11h10l5 18 9 9Z" fill="#a95735" />
    <path d="m52 66 8-27 2 15 6-15 5 25Z" fill="#7d4131" />
    <path d="M0 78Q35 39 88 65L130 90V100H0Z" fill="#d58149" />
    <path d="M0 100Q14 92 48 82T130 54V100Z" fill="#ae5438" />
    <path d="M6 100Q73 64 130 89V100Z" fill="#f5bd73" />
  {:else if game === 'poker'}
    <ellipse cx="65" cy="62" rx="60" ry="34" fill="#14633f" />
    <ellipse cx="65" cy="57" rx="60" ry="34" fill="#2f9566" />
    <ellipse cx="65" cy="57" rx="51" ry="27" fill="none" stroke="#ffffff59" stroke-width="1.5" />
    <g transform="rotate(-12 50 46)">
      <rect x="33" y="22" width="33" height="47" rx="4" fill="#fff" stroke="#12543a" />
      <path
        d="M49.500 33c5 6 10 9 10 14a5 5 0 0 1-8.500 3.500l1.500 6h-6l1.500-6A5 5 0 0 1 39.500 47c0-5 5-8 10-14Z"
        fill="#22223a"
      />
    </g>
    <g transform="rotate(11 80 46)">
      <rect x="64" y="22" width="33" height="47" rx="4" fill="#fff" stroke="#12543a" />
      <path
        d="M80.500 57C73 50 70 46 70 41.500a5.200 5.200 0 0 1 10.500-1.500A5.200 5.200 0 0 1 91 41.500C91 46 88 50 80.500 57Z"
        fill="#d23c4b"
      />
    </g>
    {#each [[101, 76], [101, 71], [101, 66]] as [x, y]}
      <ellipse cx={x} cy={y} rx="11" ry="5.500" fill="#f0bf6e" stroke="#a7692b" />
    {/each}
  {/if}
</svg>
