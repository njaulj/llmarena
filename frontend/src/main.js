import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import { useI18nStore } from './stores/i18n'
import './assets/style.css'

const app = createApp(App)
app.use(createPinia())
app.use(router)

// Init i18n before mount so the first render is correct
const i18n = useI18nStore()
i18n.init()

app.mount('#app')
