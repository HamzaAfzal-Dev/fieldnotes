<script lang="ts">
  import { page } from '$app/state';
</script>

<div class="empty-state">
  <span class="eyebrow">FIELDNOTES / {page.status}</span>
  <h1>This page is unavailable.</h1>
  <p>Your next thought can start in the library.</p>
  <a href="/library" class="primary">Back to library</a>
</div>
