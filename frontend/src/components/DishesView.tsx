import React, { useEffect, useMemo, useRef, useState } from 'react'
import { reportError } from '../notify'
import { Trans, useTranslation } from 'react-i18next'
import { Dish, DishStatus, CourseType, SourceType, SlotDishNote, DishImportResult } from '../types'
import { api } from '../api'
import { getLocalizedStatusName, getLocalizedCourseName, getLocalizedSourceName } from '../taxonomyUtils'
import {
  Plus,
  Search,
  ExternalLink,
  Book,
  Meh,
  ThumbsUp,
  ThumbsDown,
  Filter,
  Trash2,
  Edit2,
  MessageSquare,
  Calendar,
  X,
  Loader2,
  Upload,
  Download,
  FileSpreadsheet,
  FileText,
  FileCode,
  ChevronDown,
  CheckCircle2,
  AlertTriangle,
  AlertCircle,
  FileCheck,
  ChevronsRight,
  ChevronsLeft,
  Tag as TagIcon,
} from 'lucide-react'
import { Tag } from '../types'
import { importErrorLabel } from './importErrorLabel'
import { ImportNewItems } from './ImportNewItems'
import { DishModal } from './DishModal'
import { useModalDialog } from '../useModalDialog'

// Inline markup allowed in the import help strings of the locale files (#115).
const IMPORT_HELP_MARKUP = { b: <strong />, c: <code />, i: <em /> }

interface DishesViewProps {
  dishes: Dish[]
  statuses: DishStatus[]
  courses: CourseType[]
  sources: SourceType[]
  availableTags?: Tag[]
  onCreateDish: (payload: {
    title: string
    description?: string
    notes?: string
    status_id: number
    course_ids: number[]
    tags?: Array<{ name: string; color?: string }>
    source_type_id?: number
    source_reference?: string
    source_url?: string
  }) => Promise<any>
  onUpdateDish: (dishId: number, payload: {
    title: string
    description?: string
    notes?: string
    status_id: number
    course_ids: number[]
    tags?: Array<{ name: string; color?: string }>
    source_type_id?: number
    source_reference?: string
    source_url?: string
  }) => Promise<void>
  onDeleteDish: (dishId: number) => Promise<void>
  onSetPreference: (dishId: number, memberId: number, rating: 'favorite' | 'neutral' | 'dislike') => Promise<void>
  onRefreshDishes?: () => Promise<void> | void
  /** Dish open for editing according to the URL (`/dishes/<id>`, #182), or null. */
  openDishId?: number | null
  /** True once the catalogue has been loaded: before that an id of the URL cannot be told from a missing dish. */
  dishesReady?: boolean
  onOpenDish?: (dishId: number) => void
  onCloseDish?: () => void
  /** The id of the URL is not in the catalogue (called once the catalogue is loaded). */
  onDishMissing?: () => void
  /** Neutral notice shown after `onDishMissing`, and its dismissal. */
  dishNotFound?: boolean
  onDismissDishNotice?: () => void
}

export const DishesView: React.FC<DishesViewProps> = ({
  dishes,
  statuses,
  courses,
  sources,
  availableTags = [],
  onCreateDish,
  onUpdateDish,
  onDeleteDish,
  onSetPreference,
  onRefreshDishes,
  openDishId = null,
  dishesReady = true,
  onOpenDish,
  onCloseDish,
  onDishMissing,
  dishNotFound = false,
  onDismissDishNotice,
}) => {
  const { t } = useTranslation()
  const [search, setSearch] = useState('')
  const [selectedCourseFilter, setSelectedCourseFilter] = useState<number | null>(null)
  const [selectedStatusFilter, setSelectedStatusFilter] = useState<number | null>(null)
  const [selectedTagNames, setSelectedTagNames] = useState<string[]>([])

  // Modal State (Create & Edit)
  const [isModalOpen, setIsModalOpen] = useState(false)
  // The edited dish comes from the URL; a new dish has no URL (isModalOpen alone)
  const urlDish = openDishId !== null ? dishes.find((d) => d.id === openDishId) : undefined
  const editingDish = urlDish ?? null

  // History Notes Drawer/Modal
  const [historyDish, setHistoryDish] = useState<Dish | null>(null)
  const [historyNotes, setHistoryNotes] = useState<SlotDishNote[]>([])
  const [loadingHistory, setLoadingHistory] = useState(false)

  // Export & Import State (Issue #2)
  const [isExportDropdownOpen, setIsExportDropdownOpen] = useState(false)
  const [isExporting, setIsExporting] = useState(false)
  const [isImportModalOpen, setIsImportModalOpen] = useState(false)
  const [importFile, setImportFile] = useState<File | null>(null)
  const [importMode, setImportMode] = useState<'skip' | 'update'>('skip')
  const [isImporting, setIsImporting] = useState(false)
  const [importResult, setImportResult] = useState<DishImportResult | null>(null)
  const [importError, setImportError] = useState<string | null>(null)

  const historyDialogRef = useRef<HTMLDivElement>(null)
  useModalDialog(historyDialogRef, { open: historyDish !== null, onClose: () => setHistoryDish(null) })
  const closeImportModal = () => {
    setIsImportModalOpen(false)
    if (importResult) {
      setImportResult(null)
      setImportFile(null)
    }
  }
  const importDialogRef = useRef<HTMLDivElement>(null)
  useModalDialog(importDialogRef, { open: isImportModalOpen, onClose: closeImportModal, closeDisabled: isImporting })

  // Compact / Expand Card State (Issue #10)
  const [expandedDishIds, setExpandedDishIds] = useState<Set<number>>(new Set())

  const handleToggleExpand = (dishId: number) => {
    setExpandedDishIds((prev) => {
      const next = new Set(prev)
      if (next.has(dishId)) {
        next.delete(dishId)
      } else {
        next.add(dishId)
      }
      return next
    })
  }

  const handleExpandAll = () => {
    setExpandedDishIds(new Set(filteredDishes.map((d) => d.id)))
  }

  const handleCollapseAll = () => {
    setExpandedDishIds(new Set())
  }

  // Tags Index for Filter Bar (Issue #7)
  const allHouseholdTags = React.useMemo(() => {
    const map = new Map<string, { id?: number; name: string; color: string }>()
    if (availableTags) {
      availableTags.forEach((t) => map.set(t.name.toLowerCase(), t))
    }
    dishes.forEach((d) => {
      d.tags?.forEach((t) => {
        if (!map.has(t.name.toLowerCase())) {
          map.set(t.name.toLowerCase(), t)
        }
      })
    })
    return Array.from(map.values()).sort((a, b) => a.name.localeCompare(b.name))
  }, [availableTags, dishes])

  const handleToggleTagFilter = (tagName: string) => {
    setSelectedTagNames((prev) =>
      prev.some((t) => t.toLowerCase() === tagName.toLowerCase())
        ? prev.filter((t) => t.toLowerCase() !== tagName.toLowerCase())
        : [...prev, tagName]
    )
  }

  const handleExport = async (format: 'xlsx' | 'csv' | 'json') => {
    setIsExportDropdownOpen(false)
    setIsExporting(true)
    try {
      await api.exportDishes(format, {
        status_id: selectedStatusFilter || undefined,
        course_id: selectedCourseFilter || undefined,
        search: search.trim() || undefined,
      })
    } catch (err) {
      alert(err instanceof Error ? err.message : t('dishes.export_failed'))
    } finally {
      setIsExporting(false)
    }
  }

  const handleDownloadTemplate = async (format: 'xlsx' | 'csv' | 'json') => {
    try {
      await api.downloadImportTemplate(format)
    } catch (err) {
      alert(err instanceof Error ? err.message : t('dishes.template_download_failed'))
    }
  }

  const handleExecuteImport = async () => {
    if (!importFile) {
      setImportError(t('dishes.import_no_file'))
      return
    }
    setImportError(null)
    setIsImporting(true)
    try {
      const res = await api.importDishes(importFile, importMode)
      setImportResult(res)
      if (res.created > 0 || res.updated > 0) {
        await onRefreshDishes?.()
      }
    } catch (err) {
      setImportError(err instanceof Error ? err.message : t('dishes.import_failed'))
    } finally {
      setIsImporting(false)
    }
  }

  const handleOpenCreate = () => {
    setIsModalOpen(true)
  }

  const handleOpenEdit = (dish: Dish) => {
    if (dishNotFound) onDismissDishNotice?.()
    onOpenDish?.(dish.id)
  }

  const handleCloseModal = () => {
    setIsModalOpen(false)
    if (openDishId !== null) onCloseDish?.()
  }

  // An id that is not in the household's catalogue (missing, or another household's: the server returns only its own
  // dishes, so the two cases are the same one) shows the plain catalogue with a neutral notice.
  const missingDishId = dishesReady && openDishId !== null && urlDish === undefined
  useEffect(() => {
    if (missingDishId) onDishMissing?.()
  }, [missingDishId, onDishMissing])

  const handleOpenHistory = async (dish: Dish) => {
    setHistoryDish(dish)
    setLoadingHistory(true)
    try {
      const notesData = await api.getDishNotes(dish.id)
      setHistoryNotes(notesData)
    } catch (err) {
      reportError('Failed to load dish notes:', err)
      setHistoryNotes([])
    } finally {
      setLoadingHistory(false)
    }
  }

  // Client-side filter (AND logic for tags, matches search in tags)
  // Ensures dish search term is always trimmed of leading and trailing spaces before filtering
  const filteredDishes = useMemo(() => {
    const trimmedSearch = search.trim().toLowerCase()
    return dishes.filter((dish) => {
      if (trimmedSearch) {
        const matchTitle = dish.title.toLowerCase().includes(trimmedSearch)
        const matchNotes = dish.notes?.toLowerCase().includes(trimmedSearch)
        const matchDesc = dish.description?.toLowerCase().includes(trimmedSearch)
        const matchTags = dish.tags?.some((t) => t.name.toLowerCase().includes(trimmedSearch))
        if (!matchTitle && !matchNotes && !matchDesc && !matchTags) return false
      }
      if (selectedStatusFilter && dish.status.id !== selectedStatusFilter) {
        return false
      }
      if (selectedCourseFilter && !dish.courses.some((c) => c.id === selectedCourseFilter)) {
        return false
      }
      if (selectedTagNames.length > 0) {
        const hasAllTags = selectedTagNames.every((st) =>
          dish.tags?.some((dt) => dt.name.toLowerCase() === st.toLowerCase())
        )
        if (!hasAllTags) return false
      }
      return true
    })
  }, [dishes, search, selectedStatusFilter, selectedCourseFilter, selectedTagNames])

  return (
    <div className="space-y-3 pb-6 md:pb-4">
      {dishNotFound && (
        <div role="status" className="flex items-center justify-between gap-3 p-3 bg-slate-100 border border-slate-200 rounded-lg text-slate-700 text-xs font-medium print:hidden">
          <span>{t('dishes.not_found')}</span>
          <button
            type="button"
            onClick={() => onDismissDishNotice?.()}
            className="px-3 py-1 rounded-lg bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 text-xs font-medium flex-shrink-0"
          >
            {t('common.close')}
          </button>
        </div>
      )}
      {/* Top Bar (G002: super compact padding) */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h2 className="text-base sm:text-lg font-semibold text-slate-900">{t('dishes.catalog_title')}</h2>
          <p className="text-xs text-slate-500">
            {t('dishes.dishes_count', { count: dishes.length })}
          </p>
        </div>

        <div className="flex items-center space-x-2 self-start sm:self-auto flex-wrap gap-y-2">
          {/* Expand / Collapse All (Issue #10 / #13: compact on mobile) */}
          <div className="flex items-center rounded-lg border border-slate-200 bg-white p-0.5 shadow-2xs">
            <button
              type="button"
              onClick={handleExpandAll}
              className="flex items-center space-x-1 px-2 py-1 text-slate-700 hover:text-brand-700 hover:bg-slate-50 text-xs font-medium rounded-md transition-colors cursor-pointer"
              title={t('dishes.btn_expand_all')}
            >
              <ChevronsRight className="w-4 h-4 text-brand-600" />
              <span className="hidden sm:inline">{t('dishes.btn_expand_all')}</span>
            </button>
            <div className="h-4 w-px bg-slate-200 mx-0.5" />
            <button
              type="button"
              onClick={handleCollapseAll}
              className="flex items-center space-x-1 px-2 py-1 text-slate-700 hover:text-slate-900 hover:bg-slate-50 text-xs font-medium rounded-md transition-colors cursor-pointer"
              title={t('dishes.btn_collapse_all')}
            >
              <ChevronsLeft className="w-4 h-4 text-slate-500" />
              <span className="hidden sm:inline">{t('dishes.btn_collapse_all')}</span>
            </button>
          </div>

          {/* Export Dropdown */}
          <div className="relative">
            <button
              onClick={() => setIsExportDropdownOpen(!isExportDropdownOpen)}
              disabled={isExporting}
              className="flex items-center space-x-1 px-2 sm:px-3 py-2 bg-white hover:bg-slate-50 text-slate-700 text-xs font-medium rounded-lg border border-slate-200 shadow-2xs transition-colors disabled:opacity-50 cursor-pointer"
              title={t('dishes.btn_export')}
            >
              {isExporting ? (
                <Loader2 className="w-4 h-4 animate-spin text-slate-600" />
              ) : (
                <Download className="w-4 h-4 text-slate-600" />
              )}
              <span className="hidden sm:inline">{t('dishes.btn_export', { count: filteredDishes.length })}</span>
              <span className="sm:hidden text-xs font-semibold">{filteredDishes.length}</span>
              <ChevronDown className="w-3 h-3 text-slate-400" />
            </button>

            {isExportDropdownOpen && (
              <>
                <div
                  className="fixed inset-0 z-20"
                  onClick={() => setIsExportDropdownOpen(false)}
                />
                <div className="absolute left-0 mt-1 w-44 bg-white rounded-lg shadow-lg border border-slate-200 py-1 z-30 animate-in fade-in zoom-in-95">
                  <button
                    onClick={() => handleExport('xlsx')}
                    className="w-full text-left px-3 py-2 text-xs text-slate-700 hover:bg-slate-50 flex items-center space-x-2 cursor-pointer"
                  >
                    <FileSpreadsheet className="w-4 h-4 text-emerald-600" />
                    <span>{t('dishes.export_excel')}</span>
                  </button>
                  <button
                    onClick={() => handleExport('csv')}
                    className="w-full text-left px-3 py-2 text-xs text-slate-700 hover:bg-slate-50 flex items-center space-x-2 cursor-pointer"
                  >
                    <FileText className="w-4 h-4 text-blue-600" />
                    <span>{t('dishes.export_csv')}</span>
                  </button>
                  <button
                    onClick={() => handleExport('json')}
                    className="w-full text-left px-3 py-2 text-xs text-slate-700 hover:bg-slate-50 flex items-center space-x-2 cursor-pointer"
                  >
                    <FileCode className="w-4 h-4 text-amber-600" />
                    <span>{t('dishes.export_json')}</span>
                  </button>
                </div>
              </>
            )}
          </div>

          {/* Import Button */}
          <button
            onClick={() => {
              setIsImportModalOpen(true)
              setImportResult(null)
              setImportFile(null)
              setImportError(null)
            }}
            className="flex items-center space-x-1 px-2 sm:px-3 py-2 bg-white hover:bg-slate-50 text-slate-700 text-xs font-medium rounded-lg border border-slate-200 shadow-2xs transition-colors cursor-pointer"
            title={t('dishes.btn_import')}
          >
            <Upload className="w-4 h-4 text-slate-600" />
            <span className="hidden sm:inline">{t('dishes.btn_import')}</span>
          </button>

          {/* New Dish Button */}
          <button
            onClick={handleOpenCreate}
            className="flex items-center justify-center space-x-1 px-3 sm:px-3 py-2 bg-brand-600 hover:bg-brand-700 text-white text-xs font-medium rounded-lg shadow-2xs transition-colors cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            <span>{t('dishes.btn_new_dish')}</span>
          </button>
        </div>
      </div>

      {/* Filters & Search (G002: compact) */}
      <div className="bg-white rounded-lg p-2 border border-slate-200 shadow-2xs space-y-2">
        {/* Search */}
        <div className="relative">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onBlur={() => setSearch((prev) => prev.trim())}
            onKeyDown={(e) => {
              if (e.key === 'Enter') setSearch((prev) => prev.trim())
            }}
            placeholder={t('dishes.search_placeholder')}
            className="w-full pl-8 pr-7 py-1 rounded-md border border-slate-200 focus:outline-none focus:ring-1 focus:ring-brand-500 text-xs"
          />
          {search && (
            <button aria-label={t('common.clear')}
              type="button"
              onClick={() => setSearch('')}
              className="text-slate-400 hover:text-slate-600 absolute right-3 top-2 text-xs p-0.5"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        {/* Course Filters */}
        <div className="flex items-center space-x-1 overflow-x-auto pb-0.5 text-xs">
          <span className="text-slate-400 font-medium px-2 flex items-center text-xs">
            <Filter className="w-3 h-3 mr-1" /> {t('dishes.dish_courses')}:
          </span>
          <button
            onClick={() => setSelectedCourseFilter(null)}
            className={`px-2 py-0.5 rounded-md font-medium whitespace-nowrap transition-colors text-xs ${
              selectedCourseFilter === null
                ? 'bg-brand-600 text-white'
                : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
            }`}
          >
            {t('common.all')}
          </button>
          {courses.map((c) => (
            <button
              key={c.id}
              onClick={() => setSelectedCourseFilter(c.id)}
              className={`px-2 py-0.5 rounded-md font-medium whitespace-nowrap transition-colors text-xs ${
                selectedCourseFilter === c.id
                  ? 'bg-brand-600 text-white'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              {getLocalizedCourseName(c.name, t)}
            </button>
          ))}
        </div>

        {/* Status Filters */}
        <div className="flex items-center space-x-1 overflow-x-auto pb-0.5 text-xs">
          <span className="text-slate-400 font-medium px-2 text-xs">{t('dishes.dish_status')}:</span>
          <button
            onClick={() => setSelectedStatusFilter(null)}
            className={`px-2 py-0.5 rounded-md font-medium whitespace-nowrap transition-colors text-xs ${
              selectedStatusFilter === null
                ? 'bg-brand-600 text-white'
                : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
            }`}
          >
            {t('common.all')}
          </button>
          {statuses.map((s) => (
            <button
              key={s.id}
              onClick={() => setSelectedStatusFilter(s.id)}
              className={`px-2 py-0.5 rounded-md font-medium whitespace-nowrap transition-colors text-xs ${
                selectedStatusFilter === s.id
                  ? 'bg-brand-600 text-white'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              {getLocalizedStatusName(s, t)}
            </button>
          ))}
        </div>

        {/* Tag Filters (AND logic) */}
        {allHouseholdTags.length > 0 && (
          <div className="flex items-center space-x-1 overflow-x-auto pb-0.5 text-xs flex-wrap gap-y-1">
            <span className="text-slate-400 font-medium px-2 flex items-center text-xs">
              <TagIcon className="w-3 h-3 mr-1 text-brand-600" /> {t('tags.filter_by_tags')}:
            </span>
            {selectedTagNames.length > 0 && (
              <button
                type="button"
                onClick={() => setSelectedTagNames([])}
                className="px-2 py-0.5 rounded-full font-medium whitespace-nowrap text-xs bg-slate-200 text-slate-700 hover:bg-slate-300 transition-colors mr-1 cursor-pointer"
              >
                {t('common.clear')} ({selectedTagNames.length})
              </button>
            )}
            {allHouseholdTags.map((tItem) => {
              const isSelected = selectedTagNames.some(
                (st) => st.toLowerCase() === tItem.name.toLowerCase()
              )
              const tagColor = tItem.color || '#16a34a'
              return (
                <button
                  key={tItem.name}
                  type="button"
                  onClick={() => handleToggleTagFilter(tItem.name)}
                  className={`px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap transition-colors flex items-center space-x-1 cursor-pointer ${
                    isSelected
                      ? 'ring-2 ring-offset-1 text-white shadow-xs'
                      : 'bg-slate-100 text-slate-700 hover:bg-slate-200 border border-slate-200/80'
                  }`}
                  style={isSelected ? { backgroundColor: tagColor, borderColor: tagColor } : {}}
                >
                  <span
                    className="w-2 h-2 rounded-full inline-block"
                    style={{ backgroundColor: isSelected ? '#ffffff' : tagColor }}
                  />
                  <span>{tItem.name}</span>
                </button>
              )
            })}
          </div>
        )}
      </div>

      {/* Dishes Cards Grid (G002: 4-5 columns on large screens, compact padding) */}
      {filteredDishes.length === 0 ? (
        <div className="bg-white rounded-lg p-6 text-center border border-slate-200">
          <p className="text-slate-500 font-medium text-xs sm:text-sm">{t('dishes.no_dishes_found')}</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-5 gap-3">
          {filteredDishes.map((dish) => {
            const isExpanded = expandedDishIds.has(dish.id)
            return (
              <div
                key={dish.id}
                className="bg-white rounded-lg border border-slate-200 hover:border-slate-300 shadow-2xs overflow-hidden flex flex-col justify-between p-3 space-y-2 transition-colors"
              >
                <div className="space-y-2">
                  {/* Header: Status, Edit & Delete, Expand/Collapse Toggle */}
                  <div className="flex items-center justify-between">
                    <span
                      className="text-xs font-medium px-2 py-0.5 rounded-full"
                      style={{
                        backgroundColor: `${dish.status.color}15`,
                        color: dish.status.color,
                      }}
                    >
                      {getLocalizedStatusName(dish.status, t)}
                    </span>

                    <div className="flex items-center space-x-1">
                      {/* G001/D004: Edit Button */}
                      <button
                        onClick={() => handleOpenEdit(dish)}
                        className="text-slate-400 hover:text-brand-600 p-2 sm:p-1 rounded-md transition-colors cursor-pointer"
                        title={t('common.edit')}
                      >
                        <Edit2 className="w-4 h-4" />
                      </button>
                      {/* Delete Button */}
                      <button
                        onClick={() => onDeleteDish(dish.id)}
                        className="text-slate-300 hover:text-rose-500 p-2 sm:p-1 rounded-md transition-colors cursor-pointer"
                        title={t('common.delete')}
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                      {/* Expand / Collapse Button (Issue #10) */}
                      <button
                        type="button"
                        onClick={() => handleToggleExpand(dish.id)}
                        className={`flex items-center justify-center px-2 py-1 sm:px-2 sm:py-0.5 rounded-md text-xs font-semibold transition-colors cursor-pointer ${
                          isExpanded
                            ? 'bg-brand-50 text-brand-700 hover:bg-brand-100 border border-brand-200'
                            : 'bg-slate-100 text-slate-600 hover:bg-slate-200 hover:text-slate-900 border border-slate-200/80'
                        }`}
                        title={isExpanded ? t('dishes.btn_collapse_dish') : t('dishes.btn_expand_dish')}
                      >
                        {isExpanded ? <ChevronsLeft className="w-4 h-4" /> : <ChevronsRight className="w-4 h-4" />}
                      </button>
                    </div>
                  </div>

                  {/* Title & (if expanded) Notes / Description */}
                  <div>
                    <h3 className="font-semibold text-slate-900 text-sm leading-snug">{dish.title}</h3>
                    {isExpanded && (
                      <div className="mt-1 space-y-1">
                        {dish.description && (
                          <p className="text-xs text-slate-600 line-clamp-3">
                            {dish.description}
                          </p>
                        )}
                        {dish.notes && (
                          <p className="text-xs text-slate-500 line-clamp-3 flex items-start space-x-1">
                            <span className="font-medium text-slate-600 not-italic shrink-0">{t('dishes.dish_notes_badge')}</span>
                            <span>{dish.notes}</span>
                          </p>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Course Badges */}
                  <div className="flex flex-wrap gap-1">
                    {dish.courses.map((c) => (
                      <span
                        key={c.id}
                        className="text-xs font-medium bg-slate-100 text-slate-700 px-2 py-0.5 rounded-md"
                      >
                        {getLocalizedCourseName(c.name, t)}
                      </span>
                    ))}
                  </div>

                  {/* Tag Badges (Issue #7) */}
                  {dish.tags && dish.tags.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {dish.tags.map((tg) => (
                        <span
                          key={tg.id || tg.name}
                          className="text-xs font-medium text-white px-2 py-0.5 rounded-full shadow-2xs"
                          style={{ backgroundColor: tg.color || '#16a34a' }}
                        >
                          {tg.name}
                        </span>
                      ))}
                    </div>
                  )}

                  {/* Attributes visible only when expanded */}
                  {isExpanded && (
                    <>
                      {/* Recipe Source Link/Reference */}
                      {(dish.source.source_reference || dish.source.source_url) && (
                        <div className="p-2 rounded-lg bg-slate-50 border border-slate-100 flex items-center justify-between text-xs text-slate-600">
                          <div className="flex items-center space-x-2 truncate text-xs">
                            <Book className="w-3 h-3 text-slate-400 flex-shrink-0" />
                            <span className="truncate">
                              {dish.source.source_reference || (dish.source.source_type_name ? getLocalizedSourceName(dish.source.source_type_name, t) : t('dishes.source_fallback'))}
                            </span>
                          </div>

                          {dish.source.source_url && (
                            <a
                              href={dish.source.source_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="flex items-center space-x-0.5 text-brand-600 hover:text-brand-700 font-medium ml-2 flex-shrink-0 text-xs"
                            >
                              <span>{t('dishes.source_link')}</span>
                              <ExternalLink className="w-3 h-3" />
                            </a>
                          )}
                        </div>
                      )}

                      {/* J001: Historical Notes Button */}
                      <button
                        type="button"
                        onClick={() => handleOpenHistory(dish)}
                        className="w-full flex items-center justify-center space-x-2 py-1 px-2 rounded-lg bg-slate-50 hover:bg-slate-100 border border-slate-200/60 text-xs font-medium text-slate-600 hover:text-brand-700 transition-colors"
                      >
                        <MessageSquare className="w-3 h-3 text-brand-600" />
                        <span>{t('dishes.meal_notes_history')}</span>
                      </button>
                    </>
                  )}
                </div>

                {/* Per-Member Preferences Matrix (visible only when expanded) */}
                {isExpanded && (
                  <div className="pt-2 border-t border-slate-100 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-medium text-slate-500 block">
                        {t('dishes.diners_preference_label')}
                      </span>
                      <span className="flex items-center gap-3 text-xs text-slate-500">
                        <span className="flex items-center gap-1"><ThumbsUp className="w-3 h-3" />{t('dishes.legend_like')}</span>
                        <span className="flex items-center gap-1"><Meh className="w-3 h-3" />{t('dishes.legend_neutral')}</span>
                        <span className="flex items-center gap-1"><ThumbsDown className="w-3 h-3" />{t('dishes.legend_dislike')}</span>
                      </span>
                    </div>
                    <div className="space-y-1">
                      {dish.preferences.map((pref) => {
                        const isDisliked = pref.rating === 'dislike'
                        const isFavorite = pref.rating === 'favorite'

                        return (
                          <div
                            key={pref.member_id}
                            className={`flex items-center justify-between text-xs px-2 py-0.5 rounded-md transition-colors ${
                              isDisliked
                                ? 'bg-rose-50/70 border border-rose-200/80'
                                : isFavorite
                                ? 'bg-sky-50/70 border border-sky-200/80'
                                : ''
                            }`}
                          >
                            <div className="flex items-center space-x-1 min-w-0">
                              <span
                                className="w-2 h-2 rounded-full flex-shrink-0"
                                style={{ backgroundColor: pref.avatar_color || '#3B82F6' }}
                              />
                              <span className="text-slate-700 font-medium text-xs truncate">{pref.member_name}</span>
                              {isDisliked && (
                                <span className="text-xs font-semibold text-rose-700 bg-rose-100 px-1 py-0.5 rounded-md border border-rose-200">
                                  {t('dishes.pref_dislike')}
                                </span>
                              )}
                              {isFavorite && (
                                <span className="text-xs font-semibold text-sky-700 bg-sky-100 px-1 py-0.5 rounded-md border border-sky-200">
                                  {t('dishes.pref_favorite_btn')}
                                </span>
                              )}
                            </div>

                            {/* 3-State Toggle: favorite (Blu sfumato), neutral (Verde), dislike (Rosso sfumato) */}
                            <div className="flex rounded-md border border-slate-200 overflow-hidden bg-slate-50">
                              <button
                                type="button"
                                onClick={() => onSetPreference(dish.id, pref.member_id, 'favorite')}
                                title={t('dishes.pref_favorite_tooltip', { name: pref.member_name })}
                                className={`px-2 py-1 sm:px-2 sm:py-0.5 flex items-center transition-colors cursor-pointer ${
                                  isFavorite
                                    ? 'bg-sky-100 text-sky-800 font-semibold'
                                    : 'text-slate-400 hover:text-sky-600 hover:bg-sky-50'
                                }`}
                              >
                                <ThumbsUp className={`w-3 h-3 ${isFavorite ? 'fill-sky-500 text-sky-600' : ''}`} />
                              </button>

                              <button
                                type="button"
                                onClick={() => onSetPreference(dish.id, pref.member_id, 'neutral')}
                                title={t('dishes.pref_neutral_tooltip', { name: pref.member_name })}
                                className={`px-2 py-1 sm:px-2 sm:py-0.5 flex items-center transition-colors cursor-pointer ${
                                  pref.rating === 'neutral'
                                    ? 'bg-emerald-100 text-emerald-800 font-semibold'
                                    : 'text-slate-400 hover:text-emerald-700 hover:bg-emerald-50'
                                }`}
                              >
                                <Meh className="w-3 h-3" />
                              </button>

                              <button
                                type="button"
                                onClick={() => onSetPreference(dish.id, pref.member_id, 'dislike')}
                                title={t('dishes.pref_dislike_tooltip', { name: pref.member_name })}
                                className={`px-2 py-1 sm:px-2 sm:py-0.5 flex items-center space-x-0.5 transition-colors cursor-pointer ${
                                  isDisliked
                                    ? 'bg-rose-100 text-rose-700 font-semibold border border-rose-200'
                                    : 'text-slate-400 hover:text-rose-600 hover:bg-rose-50'
                                }`}
                              >
                                <ThumbsDown className="w-3 h-3" />
                                <span className="text-xs font-semibold">{t('dishes.pref_dislike')}</span>
                              </button>
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}

      {/* Modal: Nuovo / Modifica Piatto */}
      <DishModal
        isOpen={isModalOpen || urlDish !== undefined}
        onClose={handleCloseModal}
        dish={editingDish}
        courses={courses}
        statuses={statuses}
        sources={sources}
        availableTags={allHouseholdTags}
        dishes={dishes}
        onSave={async (payload, dishId) => {
          if (dishId) {
            await onUpdateDish(dishId, payload)
          } else {
            await onCreateDish(payload)
          }
        }}
        onSetPreference={onSetPreference}
      />

      {/* Modal: Storico Note Dai Pasti (J001) */}
      {historyDish && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 flex items-center justify-center p-3 sm:p-4">
          <div ref={historyDialogRef} role="dialog" aria-modal="true" aria-labelledby="dish-history-title" className="bg-white rounded-xl p-5 max-w-md w-full max-h-[85vh] flex flex-col space-y-3 shadow-xl">
            <div className="flex items-center justify-between pb-2 border-b border-slate-100">
              <div className="flex items-center space-x-2">
                <Calendar className="w-4 h-4 text-brand-600" />
                <h3 id="dish-history-title" className="font-semibold text-sm sm:text-base text-slate-900 truncate">
                  {t('dishes.history_notes_title', { title: historyDish.title })}
                </h3>
              </div>
              <button aria-label={t('common.close')}
                onClick={() => setHistoryDish(null)}
                className="text-slate-400 hover:text-slate-600 p-1"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto space-y-2 pr-1">
              {loadingHistory ? (
                <div className="py-8 flex justify-center text-slate-400">
                  <Loader2 className="w-6 h-6 animate-spin text-brand-600" />
                </div>
              ) : historyNotes.length === 0 ? (
                <p className="text-xs text-slate-400 text-center py-6">
                  {t('dishes.no_history_notes')}
                  <br />
                  <span className="text-xs text-slate-400 mt-1 block">
                    {t('dishes.no_history_notes_help')}
                  </span>
                </p>
              ) : (
                historyNotes.map((n) => (
                  <div
                    key={n.id}
                    className="p-3 rounded-lg border border-slate-200/80 bg-slate-50 space-y-1 text-xs"
                  >
                    <div className="flex items-center justify-between text-xs text-slate-500">
                      <span className="font-medium text-slate-700">
                        {n.meal_date} ({n.meal_type_name})
                      </span>
                    </div>
                    <p className="text-slate-800 text-xs whitespace-pre-wrap">{n.note}</p>
                  </div>
                ))
              )}
            </div>

            <div className="pt-2 border-t border-slate-100 flex justify-end">
              <button
                type="button"
                onClick={() => setHistoryDish(null)}
                className="px-4 py-2 rounded-lg text-xs font-medium bg-slate-100 hover:bg-slate-200 text-slate-700 cursor-pointer"
              >
                {t('common.close')}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Import Modal (Issue #2) */}
      {isImportModalOpen && (
        <div className="fixed inset-0 bg-slate-900/50 z-50 flex items-center justify-center p-3 sm:p-4">
          <div ref={importDialogRef} role="dialog" aria-modal="true" aria-labelledby="dish-import-title" className="bg-white rounded-xl max-w-lg w-full p-4 sm:p-5 shadow-xl border border-slate-200 max-h-[92vh] flex flex-col space-y-3 overflow-hidden animate-in fade-in zoom-in-95">
            {/* Modal Header */}
            <div className="flex items-center justify-between pb-2 border-b border-slate-100">
              <div className="flex items-center space-x-2">
                <div className="p-2 bg-brand-50 rounded-lg text-brand-600">
                  <Upload className="w-4 h-4" />
                </div>
                <div>
                  <h3 id="dish-import-title" className="font-semibold text-slate-800 text-sm sm:text-base">
                    {t('dishes.import_title')}
                  </h3>
                  <p className="text-xs text-slate-500">
                    {t('dishes.import_subtitle')}
                  </p>
                </div>
              </div>
              <button aria-label={t('common.close')}
                type="button"
                onClick={closeImportModal}
                disabled={isImporting}
                className="p-1 text-slate-400 hover:text-slate-600 rounded-lg hover:bg-slate-100 transition-colors disabled:opacity-50"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Modal Body */}
            <div className="flex-1 overflow-y-auto space-y-4 pr-0.5 text-xs text-slate-700">
              {importResult ? (
                /* Import Summary Screen */
                <div className="space-y-3">
                  <div className="p-3 bg-emerald-50 rounded-lg border border-emerald-200 space-y-2">
                    <div className="flex items-center space-x-2 text-emerald-800 font-semibold text-xs sm:text-sm">
                      <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                      <span>{t('dishes.import_done')}</span>
                    </div>
                    <div className="grid grid-cols-3 gap-2 pt-1 text-center">
                      <div className="bg-white p-2 rounded-md border border-emerald-100">
                        <span className="block text-emerald-700 font-semibold text-base">{importResult.created}</span>
                        <span className="text-xs text-slate-500">{t('dishes.import_created')}</span>
                      </div>
                      <div className="bg-white p-2 rounded-md border border-emerald-100">
                        <span className="block text-blue-700 font-semibold text-base">{importResult.updated}</span>
                        <span className="text-xs text-slate-500">{t('dishes.import_updated')}</span>
                      </div>
                      <div className="bg-white p-2 rounded-md border border-emerald-100">
                        <span className="block text-slate-600 font-semibold text-base">{importResult.skipped}</span>
                        <span className="text-xs text-slate-500">{t('dishes.import_skipped')}</span>
                      </div>
                    </div>
                  </div>

                  <ImportNewItems courses={importResult.created_courses ?? []} sources={importResult.created_sources ?? []} />

                  {importResult.errors.length > 0 && (
                    <div className="p-3 bg-amber-50 rounded-lg border border-amber-200 space-y-2">
                      <div className="flex items-center space-x-2 text-amber-800 font-semibold text-xs">
                        <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                        <span>{t('dishes.import_rejected_rows', { count: importResult.errors.length })}</span>
                      </div>
                      <div className="max-h-40 overflow-y-auto space-y-1 pr-1 text-xs">
                        {importResult.errors.map((err, i) => (
                          <div key={i} className="p-2 bg-white rounded-md border border-amber-100 text-slate-700">
                            <span className="font-medium text-amber-800">{importErrorLabel(err.row, importFile?.name, t)}:</span>{' '}
                            {err.dish_title ? <span className="font-medium text-slate-800">[{err.dish_title}] </span> : ''}
                            <span className="text-slate-600">{err.error}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                /* Import Upload & Config Form */
                <>
                  {/* File Upload Dropzone */}
                  <div>
                    <label className="block font-medium text-slate-700 mb-1 text-xs">
                      {t('dishes.import_file_label')} <span className="text-rose-500">*</span>
                    </label>
                    <div className="border-2 border-dashed border-slate-200 hover:border-brand-400 rounded-lg p-4 text-center bg-slate-50/60 transition-colors">
                      {importFile ? (
                        <div className="flex items-center justify-between bg-white p-3 rounded-lg border border-slate-200 shadow-2xs">
                          <div className="flex items-center space-x-2 text-left overflow-hidden">
                            {importFile.name.endsWith('.xlsx') ? (
                              <FileSpreadsheet className="w-6 h-6 text-emerald-600 shrink-0" />
                            ) : importFile.name.endsWith('.json') ? (
                              <FileCode className="w-6 h-6 text-amber-600 shrink-0" />
                            ) : (
                              <FileText className="w-6 h-6 text-blue-600 shrink-0" />
                            )}
                            <div className="truncate">
                              <p className="font-medium text-slate-800 text-xs truncate">{importFile.name}</p>
                              <p className="text-xs text-slate-400">
                                {(importFile.size / 1024).toFixed(1)} KB
                              </p>
                            </div>
                          </div>
                          <button aria-label={t('dishes.remove_file')}
                            type="button"
                            onClick={() => setImportFile(null)}
                            className="p-1 text-slate-400 hover:text-rose-600 hover:bg-rose-50 rounded-md cursor-pointer"
                            title={t('dishes.remove_file')}
                          >
                            <X className="w-4 h-4" />
                          </button>
                        </div>
                      ) : (
                        <label className="cursor-pointer block">
                          <Upload className="w-7 h-7 mx-auto text-slate-400 mb-1" />
                          <span className="text-xs font-medium text-brand-600 hover:underline">
                            {t('dishes.import_choose_file')}
                          </span>{' '}
                          <span className="text-xs text-slate-500">{t('dishes.import_or_drop')}</span>
                          <p className="text-xs text-slate-400 mt-1">{t('dishes.import_formats_hint')}</p>
                          <input
                            type="file"
                            accept=".xlsx,.csv,.json"
                            onChange={(e) => {
                              if (e.target.files && e.target.files[0]) {
                                setImportFile(e.target.files[0])
                                setImportError(null)
                              }
                            }}
                            className="hidden"
                          />
                        </label>
                      )}
                    </div>
                  </div>

                  {/* Duplicate Strategy */}
                  <div className="p-3 bg-slate-50 rounded-lg border border-slate-200 space-y-2">
                    <span className="block font-medium text-slate-800 text-xs">
                      {t('dishes.import_duplicates_label')}
                    </span>
                    <div className="space-y-2">
                      <label className="flex items-start space-x-2 cursor-pointer">
                        <input
                          type="radio"
                          name="importMode"
                          checked={importMode === 'skip'}
                          onChange={() => setImportMode('skip')}
                          className="mt-0.5 text-brand-600 focus:ring-brand-500 cursor-pointer"
                        />
                        <div>
                          <span className="font-medium text-slate-800 text-xs">{t('dishes.import_mode_skip')}</span>
                          <span className="block text-xs text-slate-500">
                            {t('dishes.import_mode_skip_hint')}
                          </span>
                        </div>
                      </label>
                      <label className="flex items-start space-x-2 cursor-pointer">
                        <input
                          type="radio"
                          name="importMode"
                          checked={importMode === 'update'}
                          onChange={() => setImportMode('update')}
                          className="mt-0.5 text-brand-600 focus:ring-brand-500 cursor-pointer"
                        />
                        <div>
                          <span className="font-medium text-slate-800 text-xs">{t('dishes.import_mode_update')}</span>
                          <span className="block text-xs text-slate-500">
                            {t('dishes.import_mode_update_hint')}
                          </span>
                        </div>
                      </label>
                    </div>
                  </div>

                  {/* Template & Instructions Box */}
                  <div className="p-3 bg-slate-50/80 rounded-lg border border-slate-200/80 space-y-2 text-xs text-slate-600">
                    <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1">
                      <span className="font-medium text-slate-800">{t('dishes.import_templates_label')}</span>
                      <div className="flex items-center space-x-2 flex-wrap">
                        <button
                          type="button"
                          onClick={() => handleDownloadTemplate('xlsx')}
                          className="text-emerald-700 hover:text-emerald-800 font-medium hover:underline flex items-center space-x-0.5 cursor-pointer text-xs"
                        >
                          <FileSpreadsheet className="w-3 h-3" />
                          <span>Excel</span>
                        </button>
                        <span className="text-slate-300">|</span>
                        <button
                          type="button"
                          onClick={() => handleDownloadTemplate('csv')}
                          className="text-blue-700 hover:text-blue-800 font-medium hover:underline flex items-center space-x-0.5 cursor-pointer text-xs"
                        >
                          <FileText className="w-3 h-3" />
                          <span>CSV</span>
                        </button>
                        <span className="text-slate-300">|</span>
                        <button
                          type="button"
                          onClick={() => handleDownloadTemplate('json')}
                          className="text-amber-700 hover:text-amber-800 font-medium hover:underline flex items-center space-x-0.5 cursor-pointer text-xs"
                        >
                          <FileCode className="w-3 h-3" />
                          <span>JSON</span>
                        </button>
                      </div>
                    </div>
                    <p className="text-xs text-slate-500 leading-relaxed">
                      • <Trans i18nKey="dishes.import_fields_required" components={IMPORT_HELP_MARKUP} /><br />
                      • <Trans i18nKey="dishes.import_fields_optional" components={IMPORT_HELP_MARKUP} /><br />
                      • <Trans i18nKey="dishes.import_fields_english" components={IMPORT_HELP_MARKUP} />
                    </p>
                  </div>

                  {importError && (
                    <div className="p-3 bg-rose-50 border border-rose-200 rounded-lg flex items-start space-x-2 text-rose-700 text-xs">
                      <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                      <span>{importError}</span>
                    </div>
                  )}
                </>
              )}
            </div>

            {/* Modal Footer */}
            <div className="pt-2 border-t border-slate-100 flex items-center justify-end space-x-2">
              {importResult ? (
                <button
                  type="button"
                  onClick={closeImportModal}
                  className="px-4 py-2 bg-brand-600 hover:bg-brand-700 text-white font-medium text-xs rounded-lg transition-colors cursor-pointer"
                >
                  {t('common.close')}
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    onClick={() => setIsImportModalOpen(false)}
                    disabled={isImporting}
                    className="px-4 py-2 rounded-lg text-xs font-medium bg-slate-100 hover:bg-slate-200 text-slate-700 transition-colors disabled:opacity-50 cursor-pointer"
                  >
                    {t('common.cancel')}
                  </button>
                  <button
                    type="button"
                    onClick={handleExecuteImport}
                    disabled={!importFile || isImporting}
                    className="flex items-center space-x-2 px-4 py-2 bg-brand-600 hover:bg-brand-700 text-white font-medium text-xs rounded-lg shadow-2xs transition-colors disabled:opacity-50 cursor-pointer"
                  >
                    {isImporting ? (
                      <>
                        <Loader2 className="w-4 h-4 animate-spin" />
                        <span>{t('dishes.importing')}</span>
                      </>
                    ) : (
                      <>
                        <FileCheck className="w-4 h-4" />
                        <span>{t('dishes.import_btn_start')}</span>
                      </>
                    )}
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
