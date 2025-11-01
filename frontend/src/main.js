import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import axios from 'axios'

// Axios設定
axios.defaults.baseURL = process.env.VUE_APP_API_URL || 'http://localhost:5000'

const app = createApp(App)
app.use(router)
app.mount('#app')

