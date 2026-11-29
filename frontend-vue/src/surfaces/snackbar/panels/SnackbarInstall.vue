<template>
  <section aria-labelledby="install-heading">
    <h2 id="install-heading">Install Snackbar on macOS</h2>
    <p>Run these commands in Terminal from your uCore checkout.</p>
    <h3>Popcorn menu bar</h3>
    <pre><code>bash scripts/install_ucore_menu_launchd.sh</code></pre>
    <p>Install uCore and its backend environment first. Open Clipboard from the Popcorn menu or press Control–Command–V.</p>
    <h3>Safari web app</h3>
    <pre><code>bash scripts/enable-engineering-https.sh install</code></pre>
    <p>Use macOS Sonoma or later, with the local mkcert certificate trusted. Choose File → Add to Dock in Safari. Keep the local HTTPS instance running while using the app.</p>
    <div class="installer-links">
      <a class="usx-btn" href="https://localhost:5176/">Open Safari install page</a>
      <a class="usx-btn" href="/icon-1024.png" download="uCore.png">Download Dock icon</a>
      <a class="usx-btn" href="https://support.apple.com/en-ca/104996">Safari installation guide</a>
    </div>
  </section>
</template>


<style scoped>
pre { max-inline-size: 100%; overflow-x: auto; }
.installer-links { display: flex; flex-wrap: wrap; gap: var(--usx-spacing-sm); }
</style>
