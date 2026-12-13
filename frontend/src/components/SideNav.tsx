import React, { useEffect, useRef, useState } from 'react'
import { Utensils, Calendar, BookOpen, Users, UserCheck, LogOut, Palette, KeyRound, UserRound, X, Globe, ChevronRight } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { AuthUser } from '../types'
import { ThemeSelector } from './ThemeSelector'
import { LanguageSelector, currentLanguage } from './LanguageSelector'
import { useModalDialog } from '../useModalDialog'
import type { Section } from '../useSection'

type Icon = typeof Utensils

const GROUPS: { id: string; labelKey: string; items: { id: Section; Icon: Icon; labelKey: string }[] }[] = [
  {
    id: 'views',
    labelKey: 'nav.group_views',
    items: [
      { id: 'today', Icon: Utensils, labelKey: 'nav.today' },
      { id: 'calendar', Icon: Calendar, labelKey: 'nav.calendar' },
    ],
  },
  {
    id: 'config',
    labelKey: 'nav.group_config',
    items: [
      { id: 'dishes', Icon: BookOpen, labelKey: 'nav.dishes' },
      { id: 'members', Icon: Users, labelKey: 'nav.members' },
      { id: 'defaults', Icon: UserCheck, labelKey: 'nav.defaults' },
    ],
  },
]

interface SideNavProps {
  activeSection: Section
  onSelectSection: (section: Section) => void
  desktopOpen: boolean
  mobileOpen: boolean
  onCloseMobile: () => void
  user?: AuthUser | null
  userName?: string | null
  onLogout: () => void
  onChangePassword: () => void
}

// The panel sits on brand-800 (never the extremes 50/900): brand-100 text and captions, white on hover and for the active entry,
// whose pill is a translucent white (8%) so it keeps its contrast on every theme (guarded by themeUtils.contrast.test.ts).
const itemBase =
  'w-full flex items-center gap-2 px-3 py-2 rounded-md text-sm font-medium transition-colors cursor-pointer text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70'
const itemIdle = 'text-brand-100 hover:text-white hover:bg-white/5'
const itemActive = 'bg-white/[0.08] text-white'

/**
 * Navigation panel (#179): a collapsible column on desktop, an overlay opened by the hamburger on mobile.
 * Views, setup, settings (theme, language, password) and sign out all live here, so there is one list of entries.
 */
export const SideNav: React.FC<SideNavProps> = ({
  activeSection,
  onSelectSection,
  desktopOpen,
  mobileOpen,
  onCloseMobile,
  user = null,
  userName = null,
  onLogout,
  onChangePassword,
}) => {
  const { t, i18n } = useTranslation()
  const [isThemeModalOpen, setIsThemeModalOpen] = useState(false)
  const [isLanguageModalOpen, setIsLanguageModalOpen] = useState(false)
  const panelRef = useRef<HTMLElement>(null)

  // The overlay behaves as a dialog: focus stays inside, Esc closes, focus returns to the hamburger.
  useModalDialog(panelRef, { open: mobileOpen, onClose: onCloseMobile })

  useEffect(() => {
    if (!mobileOpen) return
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = previous
    }
  }, [mobileOpen])

  const languageName = currentLanguage(i18n.language).label
  const shownUserName = user ? userName || user.email.split('@')[0] : null
  const userTitle = user ? `${user.email} (${t(user.role === 'owner' ? 'users.role_owner' : 'users.role_member')})` : ''

  const asideClass = [
    'flex-col w-64 flex-shrink-0 bg-brand-800 overflow-y-auto print:hidden',
    mobileOpen
      ? 'fixed inset-y-0 left-0 z-40 flex shadow-lg pt-[env(safe-area-inset-top,0px)]'
      : 'hidden',
    desktopOpen
      ? 'md:flex md:sticky md:top-14 md:bottom-auto md:z-auto md:h-[calc(100vh-3.5rem)] md:shadow-none md:pt-0'
      : 'md:hidden',
  ].join(' ')

  return (
    <>
      {/* Backdrop only: the dialog is the panel below (hence not the bg-slate-900 of modal overlays) */}
      {mobileOpen && (
        <div
          data-testid="side-nav-backdrop"
          onClick={onCloseMobile}
          className="md:hidden fixed inset-0 z-30 bg-slate-800/40 print:hidden"
          aria-hidden="true"
        />
      )}

      <aside
        id="side-nav"
        ref={panelRef}
        role={mobileOpen ? 'dialog' : undefined}
        aria-modal={mobileOpen ? true : undefined}
        aria-label={t('nav.panel_label')}
        className={asideClass}
      >
        <div className="md:hidden flex items-center justify-between gap-2 px-3 py-2 border-b border-white/10">
          {shownUserName ? (
            <span className="flex items-center gap-1 min-w-0 text-xs font-medium text-brand-100" title={userTitle}>
              <UserRound className="w-4 h-4 text-brand-200 flex-shrink-0" />
              <span className="truncate">{shownUserName}</span>
            </span>
          ) : (
            <span />
          )}
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label={t('nav.close_menu')}
            className="flex items-center justify-center w-8 h-8 rounded-md text-brand-100 hover:text-white hover:bg-white/10 cursor-pointer flex-shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <nav className="flex flex-col gap-4 p-2">
          {GROUPS.map((group) => (
            <section key={group.id} aria-labelledby={`nav-group-${group.id}`} className="flex flex-col gap-1">
              <h2 id={`nav-group-${group.id}`} className="px-3 text-xs font-semibold text-brand-100">
                {t(group.labelKey)}
              </h2>
              {group.items.map(({ id, Icon, labelKey }) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => {
                    onSelectSection(id)
                    onCloseMobile()
                  }}
                  aria-current={activeSection === id ? 'page' : undefined}
                  className={`${itemBase} ${activeSection === id ? itemActive : itemIdle}`}
                >
                  <Icon className="w-4 h-4 text-brand-200 flex-shrink-0" />
                  <span>{t(labelKey)}</span>
                </button>
              ))}
            </section>
          ))}

          <section aria-labelledby="nav-group-settings" className="flex flex-col gap-1">
            <h2 id="nav-group-settings" className="px-3 text-xs font-semibold text-brand-100">
              {t('nav.group_settings')}
            </h2>
            <button
              type="button"
              onClick={() => {
                setIsThemeModalOpen(true)
                onCloseMobile()
              }}
              title={t('theme.select_theme')}
              className={`${itemBase} ${itemIdle}`}
            >
              <Palette className="w-4 h-4 text-brand-200 flex-shrink-0" />
              <span>{t('nav.theme')}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                setIsLanguageModalOpen(true)
                onCloseMobile()
              }}
              title={t('nav.select_language')}
              className={`${itemBase} ${itemIdle}`}
            >
              <Globe className="w-4 h-4 text-brand-200 flex-shrink-0" />
              <span>{t('nav.language')}</span>
              <span className="ml-auto flex items-center gap-1 text-xs text-brand-100">
                {languageName}
                <ChevronRight className="w-4 h-4" />
              </span>
            </button>

            <button
              type="button"
              onClick={() => {
                onChangePassword()
                onCloseMobile()
              }}
              title={t('nav.change_password_title')}
              className={`${itemBase} ${itemIdle}`}
            >
              <KeyRound className="w-4 h-4 text-brand-200 flex-shrink-0" />
              <span>{t('nav.change_password')}</span>
            </button>
          </section>

          <div className="border-t border-white/10 pt-2">
            <button
              type="button"
              onClick={() => {
                onLogout()
                onCloseMobile()
              }}
              title={t('nav.logout_title')}
              className={`${itemBase} ${itemIdle}`}
            >
              <LogOut className="w-4 h-4 flex-shrink-0" />
              <span>{t('nav.logout')}</span>
            </button>
          </div>
        </nav>
      </aside>

      <ThemeSelector isOpen={isThemeModalOpen} onClose={() => setIsThemeModalOpen(false)} />
      <LanguageSelector isOpen={isLanguageModalOpen} onClose={() => setIsLanguageModalOpen(false)} />
    </>
  )
}
