import React, { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AlertCircle, ChevronLeft, ChevronRight, LogOut, ShieldCheck } from 'lucide-react'
import { adminApi } from './adminApi'
import { getLocale, parseDate } from '../dateUtils'
import { AdminAccount, AdminHouseholdsPage, AdminOverview } from '../types'

const PAGE_SIZE = 25

interface AdminDashboardProps {
  admin: AdminAccount
  onLogout: () => void
}

function formatDay(value: string | null, locale: string): string {
  if (!value) return '-'
  // A plain date (meal range) is a calendar day, not an instant: parse it without a time zone shift.
  const date = /^\d{4}-\d{2}-\d{2}$/.test(value) ? parseDate(value) : new Date(value)
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium' }).format(date)
}

const Stat: React.FC<{ label: string; value: string | number; hint?: string }> = ({ label, value, hint }) => (
  <div className="bg-white border border-slate-200 rounded-2xl p-4">
    <dt className="text-xs text-slate-500">{label}</dt>
    <dd className="text-2xl font-semibold text-slate-900 mt-1">{value}</dd>
    {hint && <p className="text-xs text-slate-500 mt-1">{hint}</p>}
  </div>
)

export const AdminDashboard: React.FC<AdminDashboardProps> = ({ admin, onLogout }) => {
  const { t } = useTranslation()
  const locale = getLocale()
  const [overview, setOverview] = useState<AdminOverview | null>(null)
  const [pageData, setPageData] = useState<AdminHouseholdsPage | null>(null)
  const [page, setPage] = useState(1)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async (targetPage: number) => {
    setError(null)
    try {
      const [o, p] = await Promise.all([adminApi.overview(), adminApi.households(targetPage, PAGE_SIZE)])
      setOverview(o)
      setPageData(p)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('admin.load_failed'))
    }
  }, [t])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load(page)
  }, [load, page])

  const lastPage = pageData ? Math.max(1, Math.ceil(pageData.total / pageData.page_size)) : 1

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="bg-white border-b border-slate-200">
        <div className="max-w-6xl mx-auto px-4 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 min-w-0">
            <ShieldCheck className="w-5 h-5 text-brand-600 flex-shrink-0" />
            <h1 className="text-base font-semibold text-slate-900 truncate">{t('admin.title')}</h1>
          </div>
          <div className="flex items-center gap-3 min-w-0">
            <span className="text-sm text-slate-600 truncate hidden sm:inline">{admin.email}</span>
            <button
              type="button"
              onClick={onLogout}
              className="flex items-center gap-1 px-3 py-2 rounded-xl border border-slate-300 text-sm text-slate-700 hover:bg-slate-50 cursor-pointer"
            >
              <LogOut className="w-4 h-4" />
              {t('admin.logout')}
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-4 py-6 space-y-6">
        {error && (
          <div role="alert" className="p-3 bg-rose-50 border border-rose-200 rounded-xl flex items-center space-x-2 text-rose-700 text-sm">
            <AlertCircle className="w-5 h-5 flex-shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {overview && (
          <section aria-labelledby="admin-overview-title">
            <h2 id="admin-overview-title" className="text-lg font-semibold text-slate-900 mb-3">{t('admin.overview')}</h2>
            <dl className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <Stat label={t('admin.stat_households')} value={overview.households} />
              <Stat
                label={t('admin.stat_inactive')}
                value={overview.households_inactive}
                hint={t('admin.stat_inactive_hint', { days: overview.inactive_after_days, unknown: overview.households_no_access_data })}
              />
              <Stat
                label={t('admin.stat_users')}
                value={overview.users_total}
                hint={t('admin.stat_users_hint', { owners: overview.owners, members: overview.member_users, inactive: overview.users_inactive })}
              />
              <Stat label={t('admin.stat_members')} value={overview.members} />
              <Stat label={t('admin.stat_dishes')} value={overview.dishes} />
              <Stat label={t('admin.stat_tags')} value={overview.tags} />
              <Stat
                label={t('admin.stat_meals')}
                value={overview.planned_meals}
                hint={t('admin.stat_meals_hint', { recent: overview.planned_meals_last_4_weeks })}
              />
              <Stat
                label={t('admin.stat_range')}
                value={overview.first_meal_date ? `${formatDay(overview.first_meal_date, locale)} - ${formatDay(overview.last_meal_date, locale)}` : '-'}
              />
            </dl>
          </section>
        )}

        {pageData && (
          <section aria-labelledby="admin-households-title">
            <h2 id="admin-households-title" className="text-lg font-semibold text-slate-900 mb-3">{t('admin.households')}</h2>
            <div className="bg-white border border-slate-200 rounded-2xl overflow-x-auto">
              <table className="w-full text-sm text-left">
                <caption className="sr-only">{t('admin.households_caption')}</caption>
                <thead className="text-xs text-slate-500 border-b border-slate-200">
                  <tr>
                    {['col_id', 'col_name', 'col_registered', 'col_users', 'col_members', 'col_dishes', 'col_tags', 'col_meals', 'col_range', 'col_recent', 'col_login'].map((key) => (
                      <th key={key} scope="col" className="px-3 py-3 font-medium whitespace-nowrap">{t(`admin.${key}`)}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {pageData.items.map((h) => (
                    <tr key={h.id} className="border-b border-slate-100 last:border-0">
                      <td className="px-3 py-3 text-slate-500">{h.id}</td>
                      <td className="px-3 py-3 font-medium text-slate-900 whitespace-nowrap">{h.name}</td>
                      <td className="px-3 py-3 whitespace-nowrap">{formatDay(h.created_at, locale)}</td>
                      <td className="px-3 py-3 whitespace-nowrap">
                        {h.users_total}
                        <span className="text-xs text-slate-500"> {t('admin.users_detail', { owners: h.owners, members: h.member_users, inactive: h.users_inactive })}</span>
                      </td>
                      <td className="px-3 py-3">{h.members}</td>
                      <td className="px-3 py-3">{h.dishes}</td>
                      <td className="px-3 py-3">{h.tags}</td>
                      <td className="px-3 py-3">{h.planned_meals}</td>
                      <td className="px-3 py-3 whitespace-nowrap">
                        {h.first_meal_date ? `${formatDay(h.first_meal_date, locale)} - ${formatDay(h.last_meal_date, locale)}` : '-'}
                      </td>
                      <td className="px-3 py-3">{h.planned_meals_last_4_weeks}</td>
                      <td className="px-3 py-3 whitespace-nowrap">{h.last_login_at ? formatDay(h.last_login_at, locale) : t('admin.no_data')}</td>
                    </tr>
                  ))}
                  {pageData.items.length === 0 && (
                    <tr>
                      <td colSpan={11} className="px-3 py-6 text-center text-slate-500">{t('admin.no_households')}</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            {lastPage > 1 && (
              <nav aria-label={t('admin.pagination')} className="flex items-center justify-between mt-3 text-sm text-slate-600">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                  aria-label={t('admin.prev_page')}
                  className="p-2 rounded-xl border border-slate-300 disabled:opacity-50 cursor-pointer"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                <span>{t('admin.page_of', { page, total: lastPage })}</span>
                <button
                  type="button"
                  disabled={page >= lastPage}
                  onClick={() => setPage((p) => p + 1)}
                  aria-label={t('admin.next_page')}
                  className="p-2 rounded-xl border border-slate-300 disabled:opacity-50 cursor-pointer"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
              </nav>
            )}
          </section>
        )}
      </main>
    </div>
  )
}
