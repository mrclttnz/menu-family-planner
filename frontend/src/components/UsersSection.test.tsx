import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MembersView } from './MembersView'
import { api } from '../api'
import type { AuthUser, ManagedUser, Member } from '../types'

vi.mock('../api', () => ({
  api: {
    getUsers: vi.fn(),
    createUser: vi.fn(),
    updateUser: vi.fn(),
    resetUserPassword: vi.fn(),
    deleteUser: vi.fn(),
  },
}))

const member = (id: number, name: string, extra: Partial<Member> = {}): Member => ({
  id, household_id: 1, name, is_child: false, is_temporary: false, has_user: false, created_at: '', updated_at: '', ...extra,
})
const user = (id: number, email: string, memberId: number, memberName: string, extra: Partial<ManagedUser> = {}): ManagedUser => ({
  id, email, role: 'member', is_active: true, must_change_password: false, member_id: memberId, member_name: memberName,
  created_at: '', ...extra,
})
const me = (role: 'owner' | 'member'): AuthUser => ({
  id: 1, email: 'anna@example.com', role, member_id: 1, is_active: true, must_change_password: false,
})

const members = [
  member(1, 'Casa (TEMPORANEO)', { has_user: true, is_temporary: true }),
  member(2, 'Anna'),
  member(3, 'Leo', { is_child: true }),
]
const users = [user(1, 'anna@example.com', 1, 'Casa (TEMPORANEO)', { role: 'owner' }), user(2, 'marta@example.com', 4, 'Marta', { must_change_password: true })]

const renderView = (role: 'owner' | 'member' | null, over: Partial<Parameters<typeof MembersView>[0]> = {}) => {
  const props = {
    members, onAddMember: vi.fn(), onUpdateMember: vi.fn(), onDeleteMember: vi.fn().mockResolvedValue(undefined),
    onMembersChanged: vi.fn().mockResolvedValue(undefined), onCurrentUserChanged: vi.fn().mockResolvedValue(undefined), currentUser: role ? me(role) : null, ...over,
  }
  render(<MembersView {...props} />)
  return props
}

// The in-app confirmation dialog (no browser prompt): the dialog named "Confirm" and the button to press in it.
const confirmDialog = () => screen.findByRole('dialog', { name: 'Confirm' })
const answerConfirm = async (button: 'Cancel' | 'Delete' | 'Confirm') =>
  fireEvent.click(within(await confirmDialog()).getByRole('button', { name: button }))

afterEach(() => {
  vi.clearAllMocks()
  vi.restoreAllMocks()
})

describe('users section of the family page', () => {
  it('is shown to owners only and never asks the server for users otherwise', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    renderView('member')
    expect(screen.queryByRole('heading', { name: 'Users' })).not.toBeInTheDocument()
    expect(api.getUsers).not.toHaveBeenCalled()
  })

  it('lists the users with role, state and linked member; the own account cannot be removed or reset', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    renderView('owner')
    const rows = await screen.findAllByRole('listitem')
    const own = rows.find((r) => within(r).queryByText('anna@example.com'))!
    expect(within(own).getByText('(you)')).toBeInTheDocument()
    expect(within(own).getByRole('button', { name: 'Remove user' })).toBeDisabled()
    expect(within(own).getByRole('button', { name: 'Set a new temporary password' })).toBeDisabled()
    const other = rows.find((r) => within(r).queryByText('marta@example.com'))!
    expect(within(other).getByText('Must change password')).toBeInTheDocument()
    expect(within(other).getByRole('button', { name: 'Remove user' })).toBeEnabled()
  })

  it('marks members that have a user or are temporary, and does not offer to delete the ones with a user', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    renderView('owner')
    expect(screen.getAllByText('Has a user').length).toBeGreaterThan(0)
    expect(screen.getByText('Temporary')).toBeInTheDocument()
    expect(screen.getAllByTitle('Remove the user of this family member first')[0]).toBeDisabled()
  })

  it('creates a user for an existing member without a user (only those are offered)', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    vi.mocked(api.createUser).mockResolvedValue(users[1])
    const props = renderView('owner')
    fireEvent.click(await screen.findByRole('button', { name: 'Add user' }))
    const dialog = screen.getByRole('dialog', { name: 'Add a user' })
    const choices = within(dialog).getByRole('combobox', { name: 'An existing family member without a user' })
    expect(within(choices).getAllByRole('option').map((o) => o.textContent)).toEqual(['Anna', 'Leo'])

    fireEvent.change(within(dialog).getByLabelText('Email'), { target: { value: 'anna2@example.com' } })
    fireEvent.change(within(dialog).getByLabelText('Temporary password'), { target: { value: 'TempPassword1!' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Create user' }))

    await waitFor(() => expect(api.createUser).toHaveBeenCalledWith({
      email: 'anna2@example.com', password: 'TempPassword1!', role: 'member', member_id: 2 }))
    await waitFor(() => expect(props.onMembersChanged).toHaveBeenCalled())
  })

  it('creates a user together with a new member', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    vi.mocked(api.createUser).mockResolvedValue(users[1])
    renderView('owner')
    fireEvent.click(await screen.findByRole('button', { name: 'Add user' }))
    const dialog = screen.getByRole('dialog', { name: 'Add a user' })
    fireEvent.click(within(dialog).getByLabelText('A new family member'))
    fireEvent.change(within(dialog).getByLabelText('Name of the new family member'), { target: { value: 'Marta' } })
    fireEvent.change(within(dialog).getByLabelText('Email'), { target: { value: 'marta@example.com' } })
    fireEvent.change(within(dialog).getByLabelText('Temporary password'), { target: { value: 'TempPassword1!' } })
    fireEvent.change(within(dialog).getByLabelText('Role'), { target: { value: 'owner' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Create user' }))
    await waitFor(() => expect(api.createUser).toHaveBeenCalledWith({
      email: 'marta@example.com', password: 'TempPassword1!', role: 'owner', new_member_name: 'Marta', new_member_is_child: false }))
  })

  it('shows the server error and keeps the dialog open', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    vi.mocked(api.createUser).mockRejectedValue(new Error('A user with this email address already exists.'))
    renderView('owner')
    fireEvent.click(await screen.findByRole('button', { name: 'Add user' }))
    const dialog = screen.getByRole('dialog', { name: 'Add a user' })
    fireEvent.change(within(dialog).getByLabelText('Email'), { target: { value: 'marta@example.com' } })
    fireEvent.change(within(dialog).getByLabelText('Temporary password'), { target: { value: 'TempPassword1!' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Create user' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('already exists')
  })

  it('asks before deleting the temporary member left free by a relink, and does nothing if refused', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    vi.mocked(api.updateUser).mockResolvedValue({
      ...users[0], member_id: 2, member_name: 'Anna', freed_temporary_member: { id: 1, name: 'Casa (TEMPORANEO)' },
    })
    const props = renderView('owner')
    const own = (await screen.findAllByRole('listitem')).find((r) => within(r).queryByText('anna@example.com'))!
    fireEvent.click(within(own).getByRole('button', { name: 'Edit user' }))
    const dialog = screen.getByRole('dialog', { name: 'Edit anna@example.com' })
    fireEvent.change(within(dialog).getByLabelText('Linked family member'), { target: { value: '2' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save Changes' }))

    await waitFor(() => expect(api.updateUser).toHaveBeenCalledWith(1, { member_id: 2 }))
    expect(await confirmDialog()).toHaveTextContent('Casa (TEMPORANEO)')
    await answerConfirm('Cancel')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Confirm' })).not.toBeInTheDocument())
    expect(props.onDeleteMember).not.toHaveBeenCalled()
  })

  it('deletes the temporary member only after the owner confirms', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    vi.mocked(api.updateUser).mockResolvedValue({
      ...users[0], member_id: 2, member_name: 'Anna', freed_temporary_member: { id: 1, name: 'Casa (TEMPORANEO)' },
    })
    const props = renderView('owner')
    const own = (await screen.findAllByRole('listitem')).find((r) => within(r).queryByText('anna@example.com'))!
    fireEvent.click(within(own).getByRole('button', { name: 'Edit user' }))
    const dialog = screen.getByRole('dialog', { name: 'Edit anna@example.com' })
    fireEvent.change(within(dialog).getByLabelText('Linked family member'), { target: { value: '2' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save Changes' }))
    await answerConfirm('Delete')
    await waitFor(() => expect(props.onDeleteMember).toHaveBeenCalledWith(1))
  })

  it('does not send anything when nothing was changed', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    renderView('owner')
    const other = (await screen.findAllByRole('listitem')).find((r) => within(r).queryByText('marta@example.com'))!
    fireEvent.click(within(other).getByRole('button', { name: 'Edit user' }))
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Save Changes' }))
    expect(api.updateUser).not.toHaveBeenCalled()
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('asks before an owner demotes themselves', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    renderView('owner')
    const own = (await screen.findAllByRole('listitem')).find((r) => within(r).queryByText('anna@example.com'))!
    fireEvent.click(within(own).getByRole('button', { name: 'Edit user' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByLabelText('Can sign in')).toBeDisabled()
    fireEvent.change(within(dialog).getByLabelText('Role'), { target: { value: 'member' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save Changes' }))
    await answerConfirm('Cancel')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Confirm' })).not.toBeInTheDocument())
    expect(api.updateUser).not.toHaveBeenCalled()
  })

  it('sets a temporary password for another user', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    vi.mocked(api.resetUserPassword).mockResolvedValue(null)
    renderView('owner')
    const other = (await screen.findAllByRole('listitem')).find((r) => within(r).queryByText('marta@example.com'))!
    fireEvent.click(within(other).getByRole('button', { name: 'Set a new temporary password' }))
    const dialog = screen.getByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Temporary password'), { target: { value: 'ResetPass123!' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Set password' }))
    await waitFor(() => expect(api.resetUserPassword).toHaveBeenCalledWith(2, 'ResetPass123!'))
  })

  it('removes a user only after confirmation', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    vi.mocked(api.deleteUser).mockResolvedValue(null)
    const confirm = vi.spyOn(window, 'confirm')
    renderView('owner')
    const other = (await screen.findAllByRole('listitem')).find((r) => within(r).queryByText('marta@example.com'))!
    fireEvent.click(within(other).getByRole('button', { name: 'Remove user' }))
    expect(await confirmDialog()).toHaveTextContent('marta@example.com')
    await answerConfirm('Cancel')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Confirm' })).not.toBeInTheDocument())
    expect(api.deleteUser).not.toHaveBeenCalled()
    fireEvent.click(within(other).getByRole('button', { name: 'Remove user' }))
    await answerConfirm('Delete')
    await waitFor(() => expect(api.deleteUser).toHaveBeenCalledWith(2))
    expect(confirm).not.toHaveBeenCalled() // never the browser's own prompt
  })

  it('reloads who is logged in after the owner edits their own user', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    vi.mocked(api.updateUser).mockResolvedValue({ ...users[0], role: 'member', freed_temporary_member: null })
    const props = renderView('owner')
    const own = (await screen.findAllByRole('listitem')).find((r) => within(r).queryByText('anna@example.com'))!
    fireEvent.click(within(own).getByRole('button', { name: 'Edit user' }))
    const dialog = screen.getByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Role'), { target: { value: 'member' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save Changes' }))
    await answerConfirm('Confirm')
    await waitFor(() => expect(props.onCurrentUserChanged).toHaveBeenCalled())
  })

  it('shows the members read-only to a non-owner: no add form, no edit, no delete', () => {
    renderView('member')
    expect(screen.getByText('Anna')).toBeInTheDocument()
    expect(screen.getByText('Only owners can add, edit or remove family members.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add Family Member' })).not.toBeInTheDocument()
    expect(screen.queryByTitle('Edit family member')).not.toBeInTheDocument()
    expect(screen.queryByTitle('Remove family member')).not.toBeInTheDocument()
  })

  it('shows the member form and actions to an owner and asks in-app before removing a member', async () => {
    vi.mocked(api.getUsers).mockResolvedValue(users)
    const props = renderView('owner')
    expect(screen.queryByText('Only owners can add, edit or remove family members.')).not.toBeInTheDocument()
    fireEvent.click(screen.getAllByTitle('Remove family member')[0])
    await answerConfirm('Cancel')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Confirm' })).not.toBeInTheDocument())
    expect(props.onDeleteMember).not.toHaveBeenCalled()
    fireEvent.click(screen.getAllByTitle('Remove family member')[0])
    await answerConfirm('Delete')
    await waitFor(() => expect(props.onDeleteMember).toHaveBeenCalledWith(2))
  })
})
