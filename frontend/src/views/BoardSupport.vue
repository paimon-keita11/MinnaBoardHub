<template>
  <section class="card support">
    <h2 class="card-title">掲示板を支援する</h2>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <template v-if="config === null"><p v-if="!error">支援機能の設定を確認しています。</p></template>
    <p v-else-if="!config.enabled">現在、支援決済を利用できません。</p>
    <p v-else-if="!authState.username">支援するにはログインしてください。</p>
    <template v-else>
      <p v-if="config.test_mode">テスト決済です。実際の請求は発生しません。</p>
      <form v-if="!showPayment" @submit.prevent="begin()">
        <div class="form-group">
          <label for="support-amount">支援金額（100〜10,000円）</label>
          <input id="support-amount" v-model.number="amount" type="number"
            min="100" max="10000" step="1" required :disabled="busy">
        </div>
        <button :disabled="busy">カード決済へ進む</button>
      </form>
      <form v-else @submit.prevent="confirmPayment">
        <p>お支払い金額 {{ attempt.amount.toLocaleString('ja-JP') }} 円</p>
        <div ref="formContainer" class="payment-widget"></div>
        <button :disabled="busy || !ready">支払いを確定する</button>
        <button type="button" :disabled="busy" @click="closePayment">金額選択に戻る</button>
      </form>

      <section v-if="recent.length" class="history">
        <h3>支援履歴</h3>
        <ul>
          <li v-for="item in recent" :key="item.id">
            <span>{{ item.amount.toLocaleString('ja-JP') }} 円 ・ {{ labels[item.status] }}</span>
            <template v-if="item.status === 'pending'">
              <button type="button" :disabled="busy || showPayment" @click="begin(item)">再開</button>
              <button type="button" :disabled="busy || showPayment" @click="checkStatus(item.id)">結果を確認</button>
            </template>
          </li>
        </ul>
      </section>
    </template>
  </section>
</template>

<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api, { authState, loadSession, post } from '../api'

const labels = { pending: '未確定', succeeded: '決済済み', canceled: 'キャンセル済み' }
const route = useRoute()
const router = useRouter()
const config = ref(null)
const amount = ref(500)
const recent = ref([])
const error = ref('')
const notice = ref('')
const ready = ref(false)
const busy = ref(false)
const showPayment = ref(false)
const formContainer = ref(null)
let attempt
let widgets
let paymentForm

function report(exception) {
  error.value = exception.response?.data?.message || '決済処理に失敗しました。支援履歴から状況を確認できます。'
}

function remember(item) {
  recent.value = [{ id: item.id, amount: item.amount, status: item.status },
    ...recent.value.filter(previous => previous.id !== item.id)].slice(0, 10)
}

function closePayment() {
  paymentForm?.unmount()
  paymentForm = null
  widgets = null
  ready.value = false
  showPayment.value = false
}

async function showHistory(username) {
  closePayment()
  attempt = null
  recent.value = []
  if (username && config.value?.enabled) {
    try {
      const { data } = await api.get('/api/support')
      if (username === authState.username) recent.value = data
    } catch (exception) {
      report(exception)
    }
    const receipt = route.query.receipt
    if (typeof receipt === 'string' && /^[a-f0-9-]{36}$/.test(receipt)) {
      await checkStatus(receipt)
    }
  }
}

watch(() => authState.username, showHistory)
onMounted(async () => {
  const receipt = route.query.receipt
  if ('payment_flow_client_secret' in route.query || 'payment_flow_id' in route.query) {
    await router.replace({ path: '/support', query: { receipt } })
  }
  try {
    const { data } = await api.get('/api/support/config')
    config.value = data
    if (authState.username) {
      await showHistory(authState.username)
    } else {
      await loadSession()
    }
  } catch (exception) {
    config.value = null
    report(exception)
  }
})
onBeforeUnmount(closePayment)

async function begin(item) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  const username = authState.username
  try {
    if (item) {
      attempt = { id: item.id, amount: item.amount }
    } else if (attempt?.amount !== amount.value) {
      attempt = { id: crypto.randomUUID(), amount: amount.value }
    }
    const { data } = await post('/api/support', attempt)
    if (authState.username !== username) return
    remember(data)
    if (!data.client_secret) {
      if (data.status !== 'pending') attempt = null
      notice.value = data.status === 'succeeded' ? 'ご支援ありがとうございました。' : labels[data.status]
      return
    }
    const { loadPayments } = await import('@payjp/payments-js')
    const payments = await loadPayments(data.public_key)
    if (authState.username !== username) return
    if (!payments) throw new Error('PAY.JP SDK unavailable')
    widgets = payments.widgets({ clientSecret: data.client_secret })
    paymentForm = widgets.createForm('payment')
    paymentForm.on('ready', () => { ready.value = true })
    showPayment.value = true
    await nextTick()
    if (formContainer.value) paymentForm.mount(formContainer.value)
  } catch (exception) {
    closePayment()
    report(exception)
  } finally {
    busy.value = false
  }
}

async function confirmPayment() {
  if (busy.value || !widgets || !ready.value) return
  busy.value = true
  error.value = ''
  try {
    const returnUrl = new URL('/support', window.location.origin)
    returnUrl.searchParams.set('receipt', attempt.id)
    const result = await widgets.confirmPayment({ return_url: returnUrl.href })
    if (result?.error) {
      error.value = result.error.message || 'カード情報を確認してください。'
    }
  } catch (exception) {
    report(exception)
  } finally {
    busy.value = false
  }
}

async function checkStatus(id) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const { data } = await post('/api/support/' + id + '/status')
    remember(data)
    notice.value = data.status === 'succeeded' ? 'ご支援ありがとうございました。' : labels[data.status]
    if (attempt?.id === id && data.status !== 'pending') attempt = null
  } catch (exception) {
    report(exception)
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.support {
  max-width: 42rem;
}
.support p,
.support form,
.history {
  margin-top: 1rem;
}
.payment-widget {
  margin: 1rem 0;
}
.support form button + button,
.history button {
  margin-left: .5rem;
}
.history ul {
  list-style: none;
}
.history li {
  margin-top: .75rem;
}
</style>
