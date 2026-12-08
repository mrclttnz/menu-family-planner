import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { DishesView } from './DishesView'
import { api } from '../api'
import type { DishImportResult } from '../types'

vi.mock('../api', () => ({ api: { importDishes: vi.fn() } }))

// Words of the old hardcoded Italian copy of the import modal (#115): none may survive in English.
const ITALIAN = /Seleziona|Carica|Scegli|trascinalo|Formati|Ignorati|Segnalazioni|Aggiorna|Salta|piatt[io]|Piatti|esistente|stesso titolo|Campi|intestazioni|Elaborazione|Importa|Errore|riuscit/

const renderView = () =>
  render(
    <DishesView
      dishes={[]}
      statuses={[]}
      courses={[]}
      sources={[]}
      onCreateDish={vi.fn()}
      onUpdateDish={vi.fn()}
      onDeleteDish={vi.fn()}
      onSetPreference={vi.fn()}
    />,
  )

const openModal = () => {
  renderView()
  fireEvent.click(screen.getByTitle('Import'))
  return screen.getByText('Import recipes and dishes').closest('div.fixed') as HTMLElement
}

const chooseFile = (modal: HTMLElement, name: string) => {
  const input = modal.querySelector('input[type="file"]') as HTMLInputElement
  fireEvent.change(input, { target: { files: [new File(['x'], name)] } })
}

describe('DishesView import modal', () => {
  afterEach(() => vi.mocked(api.importDishes).mockReset())

  it('renders the upload form from the locale files', () => {
    const modal = openModal()
    expect(screen.getByText('Choose a file')).toBeInTheDocument()
    expect(screen.getByText('Skip dishes already present')).toBeInTheDocument()
    expect(screen.getByText('Update dishes already present')).toBeInTheDocument()
    expect(screen.getByText('If a dish is already in the catalog (same title):')).toBeInTheDocument()
    expect(screen.getByText('The existing dish will be updated with the data in the file.')).toBeInTheDocument()
    expect(screen.getByText('Required fields:').tagName).toBe('STRONG')
    expect(screen.getByText('source_url').tagName).toBe('CODE')
    expect(modal.textContent).not.toMatch(ITALIAN)
  })

  it('renders the summary and the rejected rows from the locale files', async () => {
    const result: DishImportResult = {
      total_rows: 3, created: 1, updated: 0, skipped: 1,
      errors: [{ row: 3, dish_title: 'Lasagna', error: 'status missing' }],
      created_courses: [], created_sources: [],
    }
    vi.mocked(api.importDishes).mockResolvedValue(result)
    const modal = openModal()
    chooseFile(modal, 'dishes.csv')
    fireEvent.click(screen.getByText('Start import'))
    await waitFor(() => expect(screen.getByText('Processing completed')).toBeInTheDocument())
    expect(screen.getByText('New dishes')).toBeInTheDocument()
    expect(screen.getByText('Skipped')).toBeInTheDocument()
    expect(screen.getByText('Rows not imported (1):')).toBeInTheDocument()
    expect(screen.getByText('Row 3:')).toBeInTheDocument()
    expect(modal.textContent).not.toMatch(ITALIAN)
  })

  it('falls back to a translated message when the import fails without an Error', async () => {
    vi.mocked(api.importDishes).mockRejectedValue('boom')
    const modal = openModal()
    chooseFile(modal, 'dishes.json')
    fireEvent.click(screen.getByText('Start import'))
    await waitFor(() => expect(screen.getByText('Import failed.')).toBeInTheDocument())
  })
})
