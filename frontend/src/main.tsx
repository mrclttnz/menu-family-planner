import React, { Suspense } from 'react'
import ReactDOM from 'react-dom/client'
import '@fontsource-variable/figtree'
import './i18n'
import { initTheme } from './themeUtils'
import App from './App.tsx'
import './index.css'

// Initialize user custom or default theme palette
initTheme()

// `/admin` is the superadmin area (S80, GH#186): a separate app with its own login, loaded only there so
// household users never download it and the household app never mounts next to it.
const AdminApp = React.lazy(() => import('./admin/AdminApp'))
const isAdminPath = /^\/admin(\/|$)/.test(window.location.pathname)

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    {isAdminPath ? (
      <Suspense fallback={null}>
        <AdminApp />
      </Suspense>
    ) : (
      <App />
    )}
  </React.StrictMode>,
)
