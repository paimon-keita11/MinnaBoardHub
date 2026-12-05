<template>
  <div>
    <button @click="$router.push('/')" class="back-btn">← スレッド一覧に戻る</button>

    <div v-if="error" class="error">{{ error }}</div>
    <div v-if="success" class="success">{{ success }}</div>

    <div v-if="loading && !thread" class="loading">読み込み中...</div>
    <div v-else-if="thread" class="thread-detail">
      <div class="card thread-header">
        <h2 class="card-title">{{ thread.title }}</h2>
        <div class="card-meta">
          投稿者: {{ thread.author }}
          <span v-if="!thread.author_verified">（旧投稿）</span> | {{ formatDate(thread.created_at) }}
        </div>
        <div class="card-content">{{ thread.content }}</div>
      </div>

      <div class="posts-section">
        <h3>返信 ({{ thread.posts ? thread.posts.length : 0 }})</h3>

        <div v-if="thread.posts && thread.posts.length === 0" class="empty-state">
          まだ返信がありません。最初の返信を投稿しましょう！
        </div>
        <div v-else>
          <div
            v-for="post in thread.posts"
            :key="post.id"
            class="card post-card"
          >
            <div class="card-meta">
              {{ post.author }} <span v-if="!post.author_verified">（旧投稿）</span> | {{ formatDate(post.created_at) }}
            </div>
            <div class="card-content">{{ post.content }}</div>
          </div>
        </div>
      </div>

      <p v-if="!authState.username">返信するにはログインしてください。</p>
      <div v-else class="card create-post-form">
        <h3>返信を投稿</h3>
        <div class="form-group">
          <label for="post-content">内容</label>
          <textarea
            id="post-content"
            maxlength="5000"
            v-model="newPost.content"
            placeholder="返信内容を入力"
            required
          ></textarea>
        </div>
        <button @click="createPost" :disabled="loading">
          {{ loading ? '投稿中...' : '返信を投稿' }}
        </button>
      </div>
    </div>
  </div>
</template>

<script>
import api, { authState, post } from '../api'

export default {
  name: 'ThreadDetail',
  props: {
    id: {
      type: String,
      required: true
    }
  },
  data() {
    return {
      authState,
      thread: null,
      loading: false,
      error: null,
      success: null,
      newPost: {
        content: ''
      }
    }
  },
  mounted() {
    this.fetchThread()
  },
  methods: {
    async fetchThread() {
      this.loading = true
      this.error = null
      try {
        const response = await api.get(`/api/threads/${this.id}`)
        this.thread = response.data
      } catch (err) {
        this.error = 'スレッドの取得に失敗しました: ' + (err.response?.data?.message || err.message)
      } finally {
        this.loading = false
      }
    },
    async createPost() {
      if (!this.newPost.content) {
        this.error = '内容は必須です'
        return
      }

      this.loading = true
      this.error = null
      try {
        const response = await post(`/api/threads/${this.id}/posts`, {
          content: this.newPost.content
        })
        if (!this.thread.posts) {
          this.thread.posts = []
        }
        this.thread.posts.push(response.data)
        this.newPost = { content: '' }
        this.success = '返信を投稿しました！'
        setTimeout(() => {
          this.success = null
        }, 3000)
      } catch (err) {
        this.error = '返信の投稿に失敗しました: ' + (err.response?.data?.message || err.message)
      } finally {
        this.loading = false
      }
    },
    formatDate(dateString) {
      const date = new Date(dateString)
      return date.toLocaleString('ja-JP')
    }
  }
}
</script>

<style scoped>
.back-btn {
  background-color: #7f8c8d;
  margin-bottom: 1.5rem;
}

.back-btn:hover {
  background-color: #636e72;
}

.thread-detail {
  max-width: 800px;
}

.thread-header {
  margin-bottom: 2rem;
}

.posts-section {
  margin-bottom: 2rem;
}

.posts-section h3 {
  margin-bottom: 1rem;
  color: #2c3e50;
}

.post-card {
  margin-bottom: 1rem;
}

.post-card .card-meta {
  border-bottom: 1px solid #eee;
  padding-bottom: 0.5rem;
  margin-bottom: 0.75rem;
}

.create-post-form {
  margin-top: 2rem;
}

.create-post-form h3 {
  margin-bottom: 1rem;
  color: #2c3e50;
}

.loading, .empty-state {
  text-align: center;
  padding: 3rem;
  color: #7f8c8d;
  font-size: 1.1rem;
}
</style>

