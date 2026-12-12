import React, { useState, useRef, useEffect } from 'react'
import { Utensils, Calendar, BookOpen, Users, UserCheck, LogOut, Globe, ChevronDown, Check, Palette, KeyRound, UserRound } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { AuthUser, Household } from '../types'
import { ThemeSelector } from './ThemeSelector'

interface LanguageOption {
  code: string
  label: string
  shortLabel: string
}

const SUPPORTED_LANGUAGES: LanguageOption[] = [
  { code: 'it', label: 'Italiano', shortLabel: 'IT' },
  { code: 'en', label: 'English', shortLabel: 'EN' },
]

interface NavbarProps {
  household: Household | null
  /** Who is using the app, and the name of their family member (shown next to the household name). */
  user?: AuthUser | null
  userName?: string | null
  activeTab: 'today' | 'calendar' | 'dishes' | 'members' | 'defaults'
  onSelectTab: (tab: 'today' | 'calendar' | 'dishes' | 'members' | 'defaults') => void
  onLogout: () => void
  onChangePassword: () => void
}

export const Navbar: React.FC<NavbarProps> = ({
  household,
  user = null,
  userName = null,
  activeTab,
  onSelectTab,
  onLogout,
  onChangePassword,
}) => {
  const { t, i18n } = useTranslation()
  const [isLangMenuOpen, setIsLangMenuOpen] = useState(false)
  const [isThemeModalOpen, setIsThemeModalOpen] = useState(false)
  const langMenuRef = useRef<HTMLDivElement>(null)

  // The linked member's name; until the members are loaded, the part of the email before the @.
  const shownUserName = user ? userName || user.email.split('@')[0] : null
  const userTitle = user ? `${user.email} (${t(user.role === 'owner' ? 'users.role_owner' : 'users.role_member')})` : ''

  const currentLang = i18n.language && i18n.language.startsWith('en') ? 'en' : 'it'
  const currentLangObj = SUPPORTED_LANGUAGES.find((l) => l.code === currentLang) || SUPPORTED_LANGUAGES[0]

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (langMenuRef.current && !langMenuRef.current.contains(event.target as Node)) {
        setIsLangMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
    }
  }, [])

  const handleSelectLanguage = (langCode: string) => {
    i18n.changeLanguage(langCode)
    localStorage.setItem('menu_design_language', langCode)
    setIsLangMenuOpen(false)
  }

  return (
    <header className="sticky top-0 z-30 bg-white border-b border-slate-200 pt-[env(safe-area-inset-top,0px)]">
      <div className="max-w-full xl:max-w-[1552px] mx-auto px-2 sm:px-3">
        {/* Main Header Row */}
        <div className="flex items-center justify-between min-h-[48px] sm:min-h-[56px] py-2">
          {/* Logo & Brand */}
          <div className="flex items-center space-x-2 cursor-pointer select-none" onClick={() => onSelectTab('today')}>
            <div className="w-8 h-8 rounded-lg bg-brand-600 flex items-center justify-center text-white flex-shrink-0">
              <Utensils className="w-4 h-4" />
            </div>
            <div className="flex items-center space-x-2">
              <span className="font-semibold text-xs sm:text-sm text-slate-900">{t('nav.brand')}</span>
              {household && (
                <span className="hidden sm:inline-block text-xs font-medium px-2 py-0.5 rounded-md bg-slate-100 text-slate-600 truncate max-w-[200px]" title={household.name}>
                  {household.name}
                </span>
              )}
            </div>
          </div>

          {/* Navigation Tabs (Desktop md and above) */}
          <nav className="hidden md:flex items-center space-x-1">
            <button
              onClick={() => onSelectTab('today')}
              className={`flex items-center space-x-2 px-3 py-2 rounded-md text-sm font-medium transition-colors cursor-pointer ${
                activeTab === 'today'
                  ? 'bg-slate-100 text-slate-900'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
              }`}
            >
              <Utensils className="w-4 h-4 text-slate-500" />
              <span>{t('nav.today')}</span>
            </button>

            <button
              onClick={() => onSelectTab('calendar')}
              className={`flex items-center space-x-2 px-3 py-2 rounded-md text-sm font-medium transition-colors cursor-pointer ${
                activeTab === 'calendar'
                  ? 'bg-slate-100 text-slate-900'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
              }`}
            >
              <Calendar className="w-4 h-4 text-slate-500" />
              <span>{t('nav.calendar')}</span>
            </button>

            <button
              onClick={() => onSelectTab('dishes')}
              className={`flex items-center space-x-2 px-3 py-2 rounded-md text-sm font-medium transition-colors cursor-pointer ${
                activeTab === 'dishes'
                  ? 'bg-slate-100 text-slate-900'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
              }`}
            >
              <BookOpen className="w-4 h-4 text-slate-500" />
              <span>{t('nav.dishes')}</span>
            </button>

            <button
              onClick={() => onSelectTab('members')}
              className={`flex items-center space-x-2 px-3 py-2 rounded-md text-sm font-medium transition-colors cursor-pointer ${
                activeTab === 'members'
                  ? 'bg-slate-100 text-slate-900'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
              }`}
            >
              <Users className="w-4 h-4 text-slate-500" />
              <span>{t('nav.members')}</span>
            </button>

            <button
              onClick={() => onSelectTab('defaults')}
              className={`flex items-center space-x-2 px-3 py-2 rounded-md text-sm font-medium transition-colors cursor-pointer ${
                activeTab === 'defaults'
                  ? 'bg-slate-100 text-slate-900'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
              }`}
            >
              <UserCheck className="w-4 h-4 text-slate-500" />
              <span>{t('nav.defaults')}</span>
            </button>
          </nav>

          {/* Actions: Theme, Language & Logout */}
          <div className="flex items-center space-x-2">
            {/* Who is signed in (on small screens it is in the strip under this row) */}
            {shownUserName && (
              <span className="hidden sm:flex items-center space-x-1 text-xs font-medium text-slate-700 max-w-[160px]" title={userTitle}>
                <UserRound className="w-4 h-4 text-slate-500 flex-shrink-0" />
                <span className="truncate">{shownUserName}</span>
              </span>
            )}

            {/* Theme Palette Switcher */}
            <button
              type="button"
              onClick={() => setIsThemeModalOpen(true)}
              className="flex items-center space-x-1 px-2 py-1 rounded-md text-xs font-medium border border-slate-200 hover:bg-slate-100 text-slate-700 transition-colors cursor-pointer"
              title={t('theme.select_theme')}
            >
              <Palette className="w-3 h-3 text-slate-500" />
            </button>

            {/* Language Switcher Dropdown */}
            <div className="relative" ref={langMenuRef}>
              <button
                type="button"
                onClick={() => setIsLangMenuOpen(!isLangMenuOpen)}
                className="flex items-center space-x-1 px-2 py-1 rounded-md text-xs font-medium border border-slate-200 hover:bg-slate-100 text-slate-700 transition-colors cursor-pointer"
                title={t('nav.select_language')}
              >
                <Globe className="w-3 h-3 text-slate-500" />
                <span className="font-semibold">{currentLangObj.shortLabel}</span>
                <ChevronDown className={`w-3 h-3 text-slate-400 transition-transform ${isLangMenuOpen ? 'rotate-180' : ''}`} />
              </button>

              {isLangMenuOpen && (
                <div className="absolute right-0 mt-1 w-36 bg-white rounded-md shadow-lg border border-slate-200 py-1 z-50">
                  <div className="px-3 py-1 text-xs font-semibold text-slate-400">
                    {t('nav.language')}
                  </div>
                  {SUPPORTED_LANGUAGES.map((lang) => {
                    const isSelected = currentLang === lang.code
                    return (
                      <button
                        key={lang.code}
                        type="button"
                        onClick={() => handleSelectLanguage(lang.code)}
                        className={`w-full text-left px-3 py-2 text-xs flex items-center justify-between hover:bg-slate-50 transition-colors cursor-pointer ${
                          isSelected ? 'text-brand-700 font-semibold bg-brand-50/60' : 'text-slate-700 font-medium'
                        }`}
                      >
                        <span>{lang.label}</span>
                        {isSelected && <Check className="w-4 h-4 text-brand-600" />}
                      </button>
                    )
                  })}
                </div>
              )}
            </div>

            <button
              onClick={onChangePassword}
              className="flex items-center space-x-1 text-slate-500 hover:text-slate-900 px-2 py-1 rounded-md text-xs font-medium hover:bg-slate-100 transition-colors cursor-pointer"
              title={t('nav.change_password_title')}
            >
              <KeyRound className="w-4 h-4" />
              <span className="hidden sm:inline">{t('nav.change_password')}</span>
            </button>

            <button
              onClick={onLogout}
              className="flex items-center space-x-1 text-slate-500 hover:text-rose-600 px-2 py-1 rounded-md text-xs font-medium hover:bg-rose-50 transition-colors cursor-pointer"
              title={t('nav.logout_title')}
            >
              <LogOut className="w-4 h-4" />
              <span className="hidden sm:inline">{t('nav.logout')}</span>
            </button>
          </div>
        </div>

        {/* Household and user on small screens, where the header row has no room for them */}
        {(household || shownUserName) && (
          <div className="sm:hidden flex items-center justify-between gap-2 border-t border-slate-100 py-1 px-1 text-xs text-slate-600">
            <span className="truncate font-medium" title={household?.name}>{household?.name}</span>
            {shownUserName && (
              <span className="flex items-center space-x-1 min-w-0 text-slate-700" title={userTitle}>
                <UserRound className="w-3 h-3 text-slate-500 flex-shrink-0" />
                <span className="truncate">{shownUserName}</span>
              </span>
            )}
          </div>
        )}

        {/* Mobile Navigation Tabs (Row 2 on < md screens: full width, clean, never truncated) */}
        <nav className="md:hidden flex items-center justify-around border-t border-slate-100 py-1 px-0.5 gap-1">
          <button
            onClick={() => onSelectTab('today')}
            className={`flex-1 flex items-center justify-center space-x-1 py-2 px-1 rounded-md text-xs font-medium transition-colors cursor-pointer ${
              activeTab === 'today'
                ? 'bg-slate-100 text-slate-900'
                : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
            }`}
          >
            <Utensils className="w-4 h-4 flex-shrink-0" />
            <span className="truncate">{t('nav.today')}</span>
          </button>

          <button
            onClick={() => onSelectTab('calendar')}
            className={`flex-1 flex items-center justify-center space-x-1 py-2 px-1 rounded-md text-xs font-medium transition-colors cursor-pointer ${
              activeTab === 'calendar'
                ? 'bg-slate-100 text-slate-900'
                : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
            }`}
          >
            <Calendar className="w-4 h-4 flex-shrink-0" />
            <span className="truncate">{t('nav.calendar')}</span>
          </button>

          <button
            onClick={() => onSelectTab('dishes')}
            className={`flex-1 flex items-center justify-center space-x-1 py-2 px-1 rounded-md text-xs font-medium transition-colors cursor-pointer ${
              activeTab === 'dishes'
                ? 'bg-slate-100 text-slate-900'
                : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
            }`}
          >
            <BookOpen className="w-4 h-4 flex-shrink-0" />
            <span className="truncate">{t('nav.dishes')}</span>
          </button>

          <button
            onClick={() => onSelectTab('members')}
            className={`flex-1 flex items-center justify-center space-x-1 py-2 px-1 rounded-md text-xs font-medium transition-colors cursor-pointer ${
              activeTab === 'members'
                ? 'bg-slate-100 text-slate-900'
                : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
            }`}
          >
            <Users className="w-4 h-4 flex-shrink-0" />
            <span className="truncate">{t('nav.members')}</span>
          </button>

          <button
            onClick={() => onSelectTab('defaults')}
            className={`flex-1 flex items-center justify-center space-x-1 py-2 px-1 rounded-md text-xs font-medium transition-colors cursor-pointer ${
              activeTab === 'defaults'
                ? 'bg-slate-100 text-slate-900'
                : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
            }`}
          >
            <UserCheck className="w-4 h-4 flex-shrink-0" />
            <span className="truncate">{t('nav.defaults_short')}</span>
          </button>
        </nav>
      </div>

      <ThemeSelector
        isOpen={isThemeModalOpen}
        onClose={() => setIsThemeModalOpen(false)}
      />
    </header>
  )
}
