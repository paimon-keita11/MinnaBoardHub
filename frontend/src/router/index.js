import { createRouter, createWebHistory } from 'vue-router'
import ThreadList from '../views/ThreadList.vue'
import ThreadDetail from '../views/ThreadDetail.vue'

const routes = [
  {
    path: '/support',
    component: () => import('../views/BoardSupport.vue')
  },
  {
    path: '/',
    name: 'ThreadList',
    component: ThreadList
  },
  {
    path: '/thread/:id',
    name: 'ThreadDetail',
    component: ThreadDetail,
    props: true
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

export default router

