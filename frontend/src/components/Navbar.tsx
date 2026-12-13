import React from 'react'
import { Utensils, Menu, PanelLeftClose, PanelLeftOpen, UserRound } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { AuthUser, Household } from '../types'
import { navShortcutLabel } from '../useNavPanel'

interface NavbarProps {
  household: Household | null
  /** Who is using the app, and the name of their family member (shown next to the household name). */
  user?: AuthUser | null
  userName?: string | null
  /** The navigation panel (SideNav) is open on desktop / as an overlay on mobile. */
  desktopOpen: boolean
  mobileOpen: boolean
  onToggleDesktop: () => void
  onToggleMobile: () => void
  onGoHome: () => void
}

/** Slim top bar (#179): panel toggle, brand, household and who is signed in. Every link lives in the SideNav. */
export const Navbar: React.FC<NavbarProps> = ({
  household,
  user = null,
  userName = null,
  desktopOpen,
  mobileOpen,
  onToggleDesktop,
  onToggleMobile,
  onGoHome,
}) => {
  const { t } = useTranslation()

  // The linked member's name; until the members are loaded, the part of the email before the @.
  const shownUserName = user ? userName || user.email.split('@')[0] : null
  const userTitle = user ? `${user.email} (${t(user.role === 'owner' ? 'users.role_owner' : 'users.role_member')})` : ''

  const toggleClass =
    'items-center justify-center w-8 h-8 rounded-md text-slate-600 hover:text-slate-900 hover:bg-slate-100 transition-colors cursor-pointer flex-shrink-0'

  return (
    <header className="sticky top-0 z-30 bg-white border-b border-slate-200 pt-[env(safe-area-inset-top,0px)] print:hidden">
      <div className="flex items-center justify-between gap-2 min-h-[48px] sm:min-h-[56px] py-2 px-2 sm:px-3">
        <div className="flex items-center gap-2 min-w-0">
          {/* Mobile: opens the overlay */}
          <button
            type="button"
            onClick={onToggleMobile}
            aria-label={t('nav.open_menu')}
            aria-expanded={mobileOpen}
            aria-controls="side-nav"
            className={`md:hidden flex ${toggleClass}`}
          >
            <Menu className="w-4 h-4" />
          </button>

          {/* Desktop: collapses or expands the side panel */}
          <button
            type="button"
            onClick={onToggleDesktop}
            aria-label={t(desktopOpen ? 'nav.collapse_panel' : 'nav.expand_panel')}
            title={`${t(desktopOpen ? 'nav.collapse_panel' : 'nav.expand_panel')} (${navShortcutLabel()})`}
            aria-keyshortcuts="Control+B Meta+B"
            aria-expanded={desktopOpen}
            aria-controls="side-nav"
            className={`hidden md:flex ${toggleClass}`}
          >
            {desktopOpen ? <PanelLeftClose className="w-4 h-4" /> : <PanelLeftOpen className="w-4 h-4" />}
          </button>

          <button
            type="button"
            onClick={onGoHome}
            className="flex items-center gap-2 min-w-0 select-none cursor-pointer"
          >
            <span className="w-8 h-8 rounded-lg bg-brand-600 flex items-center justify-center text-white flex-shrink-0">
              <Utensils className="w-4 h-4" />
            </span>
            <span className="font-semibold text-xs sm:text-sm text-slate-900 whitespace-nowrap">{t('nav.brand')}</span>
          </button>

          {household && (
            <span className="text-xs font-medium px-2 py-0.5 rounded-md bg-slate-100 text-slate-600 truncate max-w-[120px] sm:max-w-[200px]" title={household.name}>
              {household.name}
            </span>
          )}
        </div>

        {shownUserName && (
          <span className="hidden sm:flex items-center gap-1 text-xs font-medium text-slate-700 max-w-[160px]" title={userTitle}>
            <UserRound className="w-4 h-4 text-slate-500 flex-shrink-0" />
            <span className="truncate">{shownUserName}</span>
          </span>
        )}
      </div>
    </header>
  )
}
