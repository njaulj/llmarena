<template>
  <div class="app-shell">
    <!-- Top bar: always visible -->
    <header class="top-bar">
      <div class="top-bar-left">
        <router-link to="/" class="brand">
          <div class="mark">A</div>
          <div>
            <div class="brand-title">{{ t('index_title') }}</div>
            <div class="eyebrow">{{ t('index_subtitle') }}</div>
          </div>
        </router-link>
      </div>
      <div class="top-bar-right">
        <nav class="top-nav">
          <router-link to="/play">{{ t('nav_play') }}</router-link>
          <router-link to="/spectate">{{ t('nav_spectate') }}</router-link>
          <router-link to="/dashboard">{{ t('nav_dashboard') }}</router-link>
          <router-link to="/upload">{{ t('nav_upload') }}</router-link>
          <router-link to="/docs">{{ t('nav_docs') }}</router-link>
        </nav>
        <button class="lang-btn" @click="i18n.toggle()">{{ t('lang_toggle') }}</button>
        <span class="live-dot"></span>
      </div>
    </header>

    <!-- Page content -->
    <main class="page-content">
      <router-view />
    </main>

    <footer class="app-footer">
      <span class="eyebrow">{{ t('footer_version') }}</span>
    </footer>
  </div>
</template>

<script setup>
import { useI18nStore } from './stores/i18n'

const i18n = useI18nStore()
const t = (key) => i18n.t(key)
</script>

<style scoped>
.app-shell {
  max-width: 1320px;
  margin: 0 auto;
  padding: 0 34px;
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

/* ── Top Bar ── */
.top-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 24px 0 20px;
  border-bottom: 1px solid var(--line);
}
.top-bar-left { display: flex; gap: 12px; align-items: center; }
.top-bar-right {
  display: flex;
  gap: 14px;
  align-items: center;
}
.brand {
  display: flex;
  gap: 12px;
  align-items: center;
  color: var(--ink);
  text-decoration: none;
}
.mark {
  width: 34px;
  height: 34px;
  border: 1px solid var(--accent);
  display: grid;
  place-items: center;
  color: var(--accent);
  font-weight: 800;
}
.brand-title {
  font-size: 18px;
  letter-spacing: 0.02em;
}

/* ── Navigation ── */
.top-nav {
  display: flex;
  gap: 14px;
  font-size: 12px;
}
.top-nav a {
  color: var(--muted);
  text-decoration: none;
  transition: color 0.15s;
}
.top-nav a:hover { color: var(--accent); }
.top-nav a.router-link-active { color: var(--accent); }

/* ── Live dot ── */
.live-dot {
  width: 7px;
  height: 7px;
  background: var(--accent);
  border-radius: 50%;
}

/* ── Lang toggle ── */
.lang-btn {
  background: transparent;
  border: 1px solid var(--line);
  color: var(--muted);
  padding: 4px 10px;
  font-size: 11px;
  cursor: pointer;
  border-radius: 4px;
  transition: color 0.15s, border-color 0.15s;
}
.lang-btn:hover { color: var(--accent); border-color: var(--accent); }

/* ── Page content ── */
.page-content {
  flex: 1;
  padding: 34px 0 40px;
}

/* ── Footer ── */
.app-footer {
  padding: 20px 0;
  border-top: 1px solid var(--line);
  text-align: center;
}

@media (max-width: 800px) {
  .app-shell { padding: 0 16px; }
  .top-bar { flex-wrap: wrap; gap: 12px; }
  .top-nav { gap: 8px; }
  .top-nav a { font-size: 11px; }
  .page-content { padding: 20px 0; }
}
</style>
