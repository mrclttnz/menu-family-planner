import React, { Suspense } from 'react'
import ReactDOM from 'react-dom/client'
import '@fontsource-variable/figtree'
import './i18n'
import { Loader2 } from 'lucide-react'
import { initTheme } from './themeUtils'
import { AdminBoundary } from './admin/AdminBoundary'
import { isAdminPath } from './admin/adminRoute'
import App from './App.tsx'
import './index.css'

// Initialize user custom or default theme palette
initTheme()

// `/admin` is the superadmin area (S80, GH#186): a separate app with its own login, loaded only there so
// household users never download it and the household app never mounts next to it.
const AdminApp = React.lazy(() => import('./admin/AdminApp'))

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    {isAdminPath(window.location.pathname) ? (
      <AdminBoundary>
        <Suspense
          fallback={
            <div role="status" className="min-h-screen flex items-center justify-center">
              <Loader2 className="w-8 h-8 text-brand-600 animate-spin" />
            </div>
          }
        >
          <AdminApp />
        </Suspense>
      </AdminBoundary>
    ) : (
      <App />
    )}
  </React.StrictMode>,
)
