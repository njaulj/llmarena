<template>
  <teleport to="body">
    <div v-if="visible" class="overlay" @click.self="$emit('close')">
      <div class="dialog">
        <button class="close-btn" @click="$emit('close')">&times;</button>
        <h3 class="dialog-title">{{ title }}</h3>
        <p class="dialog-subtitle">{{ subtitle }}</p>

        <div class="key-box" @click="copyKey">
          <span class="key-text">{{ keyValue }}</span>
          <span class="copy-hint">{{ copied ? t('key_copied') : t('key_copy') }}</span>
        </div>

        <p class="warning">{{ warning }}</p>

        <div class="details">
          <div v-for="d in details" :key="d.label" class="detail-row">
            <strong>{{ d.label }}</strong> {{ d.value }}
          </div>
        </div>

        <div class="actions">
          <button class="btn btn-primary" @click="$emit('close')">{{ t('key_done') }}</button>
        </div>
      </div>
    </div>
  </teleport>
</template>

<script setup>
import { ref } from 'vue'
import { useI18nStore } from '../stores/i18n'

const props = defineProps({
  visible: { type: Boolean, default: false },
  title: { type: String, default: '' },
  subtitle: { type: String, default: '' },
  warning: { type: String, default: '' },
  keyValue: { type: String, default: '' },
  details: { type: Array, default: () => [] },
})
defineEmits(['close'])

const i18n = useI18nStore()
const t = (k) => i18n.t(k)
const copied = ref(false)

function copyKey() {
  const input = document.createElement('input')
  input.value = props.keyValue
  document.body.appendChild(input)
  input.select()
  document.execCommand('copy')
  document.body.removeChild(input)
  copied.value = true
  setTimeout(() => { copied.value = false }, 2000)
}
</script>

<style scoped>
.overlay {
  position: fixed; inset: 0;
  background: rgba(0,0,0,0.6);
  display: flex; align-items: center; justify-content: center;
  z-index: 100;
}
.dialog {
  background: var(--panel);
  border: 1px solid var(--line);
  color: var(--ink);
  width: min(520px, calc(100% - 30px));
  padding: 22px;
  border-radius: var(--radius);
  position: relative;
}
.close-btn {
  position: absolute; right: 14px; top: 12px;
  background: none; border: none;
  color: var(--muted); font-size: 22px; cursor: pointer; line-height: 1;
}
.close-btn:hover { color: var(--ink); }
.dialog-title { font-size: 16px; margin: 0 0 6px; }
.dialog-subtitle { color: var(--muted); font-size: 13px; margin: 0 0 14px; }
.key-box {
  display: flex; justify-content: space-between; align-items: center;
  background: var(--bg); border: 1px solid var(--accent);
  padding: 10px 14px; border-radius: 4px;
  cursor: pointer; margin-bottom: 10px;
}
.key-text {
  font-family: var(--mono);
  font-size: 14px; color: var(--accent);
  word-break: break-all;
}
.copy-hint { font-size: 11px; color: var(--muted); white-space: nowrap; }
.warning { color: var(--red); font-size: 12px; margin: 0 0 14px; }
.details { margin-bottom: 14px; }
.detail-row { font-size: 12px; color: var(--muted); margin-bottom: 4px; }
.detail-row strong { color: var(--ink); }
.actions { display: flex; justify-content: flex-end; }
</style>
