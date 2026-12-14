import React from 'react'
import { useTranslation } from 'react-i18next'
import { AlertCircle } from 'lucide-react'

const Failed: React.FC = () => {
  const { t } = useTranslation()
  return (
    <main className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
      <div role="alert" className="bg-white rounded-2xl shadow-xl max-w-md w-full p-6 sm:p-8 text-center">
        <AlertCircle className="w-8 h-8 text-rose-600 mx-auto mb-3" />
        <h1 className="text-lg font-semibold text-slate-900">{t('admin.reload_title')}</h1>
        <p className="text-sm text-slate-500 mt-1">{t('admin.reload_hint')}</p>
        <button
          type="button"
          onClick={() => window.location.reload()}
          className="mt-4 py-3 px-4 bg-brand-600 hover:bg-brand-700 text-white font-medium rounded-xl text-sm cursor-pointer"
        >
          {t('admin.reload')}
        </button>
      </div>
    </main>
  )
}

/** The lazy `/admin` chunk can fail to load (network, a new deploy): show a reload prompt, not a white page. */
export class AdminBoundary extends React.Component<{ children: React.ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    return this.state.failed ? <Failed /> : this.props.children
  }
}
