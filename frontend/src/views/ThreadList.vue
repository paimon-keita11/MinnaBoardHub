<template>
  <div>
    <div class="header-section">
      <h2>スレッド一覧</h2>
      <button @click="showCreateForm = !showCreateForm" class="create-btn">
        {{ showCreateForm ? 'キャンセル' : '新規スレッド作成' }}
      </button>
    </div>

    <div v-if="error" class="error">{{ error }}</div>
    <div v-if="success" class="success">{{ success }}</div>

    <div v-if="showCreateForm" class="card create-thread-form">
      <h3>新規スレッド作成</h3>
      <div class="form-group">
        <label for="title">タイトル</label>
        <input
          id="title"
          v-model="newThread.title"
          type="text"
          placeholder="スレッドタイトルを入力"
          required
        />
      </div>
      <div class="form-group">
        <label for="author">投稿者名</label>
        <input
          id="author"
          v-model="newThread.author"
          type="text"
          placeholder="匿名（省略可能）"
        />
      </div>
      <div class="form-group">
        <label for="content">内容</label>
        <textarea
          id="content"
          v-model="newThread.content"
          placeholder="スレッドの内容を入力"
          required
        ></textarea>
      </div>
      <button @click="createThread" :disabled="loading">
        {{ loading ? '作成中...' : 'スレッドを作成' }}
      </button>
    </div>

    <div v-if="loading && !threads.length" class="loading">読み込み中...</div>
    <div v-else-if="threads.length === 0" class="empty-state">
      スレッドがまだありません。最初のスレッドを作成しましょう！
    </div>
    <div v-else>
      <div
        v-for="thread in threads"
        :key="thread.id"
        class="card thread-card"
        @click="goToThread(thread.id)"
      >
        <div class="card-title">{{ thread.title }}</div>
        <div class="card-meta">
          投稿者: {{ thread.author }} | 
          投稿数: {{ thread.post_count }} | 
          {{ formatDate(thread.created_at) }}
        </div>
        <div class="card-content">{{ thread.content.substring(0, 150) }}{{ thread.content.length > 150 ? '...' : '' }}</div>
      </div>
    </div>
  </div>
</template>

<script>
import axios from 'axios'

export default {
  name: 'ThreadList',
  data() {
    return {
      threads: [],
      loading: false,
      error: null,
      success: null,
      showCreateForm: false,
      newThread: {
        title: '',
        author: '',
        content: ''
      }
    }
  },
  mounted() {
    this.fetchThreads()
  },
  methods: {
    async fetchThreads() {
      this.loading = true
      this.error = null
      try {
        const response = await axios.get('/api/threads')
        this.threads = response.data
      } catch (err) {
        this.error = 'スレッドの取得に失敗しました: ' + (err.response?.data?.message || err.message)
      } finally {
        this.loading = false
      }
    },
    async createThread() {
      if (!this.newThread.title || !this.newThread.content) {
        this.error = 'タイトルと内容は必須です'
        return
      }

      this.loading = true
      this.error = null
      try {
        const response = await axios.post('/api/threads', {
          title: this.newThread.title,
          author: this.newThread.author || '匿名',
          content: this.newThread.content
        })
        this.threads.unshift(response.data)
        this.newThread = { title: '', author: '', content: '' }
        this.showCreateForm = false
        this.success = 'スレッドを作成しました！'
        setTimeout(() => {
          this.success = null
        }, 3000)
      } catch (err) {
        this.error = 'スレッドの作成に失敗しました: ' + (err.response?.data?.message || err.message)
      } finally {
        this.loading = false
      }
    },
    goToThread(id) {
      this.$router.push(`/thread/${id}`)
    },
    formatDate(dateString) {
      const date = new Date(dateString)
      return date.toLocaleString('ja-JP')
    }
  }
}
</script>

<style scoped>
.header-section {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 2rem;
}

.header-section h2 {
  color: #2c3e50;
}

.create-btn {
  background-color: #27ae60;
}

.create-btn:hover {
  background-color: #229954;
}

.create-thread-form {
  margin-bottom: 2rem;
}

.create-thread-form h3 {
  margin-bottom: 1rem;
  color: #2c3e50;
}

.thread-card {
  cursor: pointer;
  transition: transform 0.2s;
}

.thread-card:hover {
  transform: translateY(-2px);
}

.loading, .empty-state {
  text-align: center;
  padding: 3rem;
  color: #7f8c8d;
  font-size: 1.1rem;
}
</style>

