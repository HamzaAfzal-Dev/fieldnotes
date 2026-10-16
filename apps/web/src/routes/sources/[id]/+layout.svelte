<script lang="ts">
  import { page } from '$app/state';
  let { children } = $props();
</script>

{#key page.url.pathname + page.url.search}{@render children()}{/key}
