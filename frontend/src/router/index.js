import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', name: 'home', component: () => import('../pages/HomePage.vue') },
  { path: '/play', name: 'play', component: () => import('../pages/PlayPage.vue') },
  { path: '/spectate', name: 'spectate', component: () => import('../pages/SpectatePage.vue') },
  { path: '/dashboard', name: 'dashboard', component: () => import('../pages/DashboardPage.vue') },
  { path: '/replay/:id', name: 'replay', component: () => import('../pages/ReplayPage.vue'), props: true },
  { path: '/docs', name: 'docs', component: () => import('../pages/DocsPage.vue') },
  { path: '/game/:id', name: 'game', component: () => import('../pages/GamePage.vue'), props: true },
]

export default createRouter({
  history: createWebHistory(),
  routes,
})
