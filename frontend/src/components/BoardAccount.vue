<template>
  <section class="account">
    <div v-if="authState.username" class="actions">
      <span>{{ authState.username }} でログイン中</span>
      <button :disabled="busy" @click="submit('logout')">ログアウト</button>
    </div>
    <template v-else>
      <button :aria-expanded="showForm" @click="showForm = !showForm">
        {{ showForm ? '閉じる' : 'ログイン・アカウント作成' }}
      </button>
      <form v-if="showForm" class="card account-form" @submit.prevent="submit(mode)">
        <div class="form-group">
          <label for="username">ユーザー名（半角英数字と _ を使って3〜32文字）</label>
          <input id="username" v-model="username" autocomplete="username"
            pattern="[a-zA-Z0-9_]{3,32}" maxlength="32" required>
        </div>
        <div class="form-group">
          <label for="password">パスワード（12〜128文字）</label>
          <input id="password" v-model="password" type="password"
            :autocomplete="mode === 'register' ? 'new-password' : 'current-password'"
            minlength="12" maxlength="128" required>
        </div>
        <div class="actions">
          <button :disabled="busy">{{ mode === 'login' ? 'ログイン' : 'アカウント作成' }}</button>
          <button type="button" :disabled="busy" @click="switchMode">
            {{ mode === 'login' ? '新規登録へ' : 'ログインへ' }}
          </button>
        </div>
      </form>
    </template>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { authState, changeSession, loadSession } from '../api'

const showForm = ref(false)
const mode = ref('login')
const username = ref('')
const password = ref('')
const busy = ref(false)
const error = ref('')

onMounted(async () => {
  try {
    await loadSession()
  } catch {
    error.value = 'ログイン状態を確認できませんでした。'
  }
})

function switchMode() {
  mode.value = mode.value === 'login' ? 'register' : 'login'
  error.value = ''
}

async function submit(action) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const credentials = action === 'logout' ? {} : { username: username.value, password: password.value }
    await changeSession(action, credentials)
    showForm.value = false
    mode.value = 'login'
    username.value = ''
  } catch (exception) {
    error.value = exception.response?.data?.message || '認証処理に失敗しました。'
  } finally {
    password.value = ''
    busy.value = false
  }
}
</script>

<style scoped>
.account {
  margin-bottom: 1rem;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: .75rem;
}
.account-form {
  margin-top: .75rem;
  max-width: 32rem;
}
.account > .error {
  margin-top: .75rem;
}
</style>
