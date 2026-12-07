import type { TFunction } from 'i18next'

/**
 * Label of an import error (#62). The backend numbers JSON errors by item (1-based index in the array)
 * and CSV/XLSX errors by spreadsheet row (the header is row 1); row 0 is a file-level error.
 */
export function importErrorLabel(row: number, fileName: string | undefined, t: TFunction): string {
  if (row <= 0) return t('dishes.import_error_file')
  const isJson = (fileName ?? '').toLowerCase().endsWith('.json')
  return t(isJson ? 'dishes.import_error_item' : 'dishes.import_error_row', { n: row })
}
