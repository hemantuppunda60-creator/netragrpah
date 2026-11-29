import { describe, it, expect, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import axe from 'axe-core'
import '../lib/i18n'
import { useAuthStore } from '../store/auth'
import { LoginPage } from '../features/auth/LoginPage'
import { SetupWizard } from '../features/setup/SetupWizard'

describe('LoginPage & SetupWizard', () => {
  beforeEach(() => {
    useAuthStore.setState({
      token: null,
      user: null,
      permissions: [],
      settings: {},
      initialized: true,
      needsSetup: false,
    })
  })

  it('renders login form fields and passes axe', async () => {
    const { container } = render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    )

    expect(screen.getByLabelText(/officer id/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/password/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /sign in/i })).toBeInTheDocument()

    const results = await axe.run(container)
    expect(results.violations).toEqual([])
  })

  it('renders setup wizard step 1 and passes axe', async () => {
    useAuthStore.setState({ needsSetup: true })
    const { container } = render(
      <MemoryRouter>
        <SetupWizard />
      </MemoryRouter>,
    )

    expect(screen.getByText(/first-run setup/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/setup token/i)).toBeInTheDocument()

    const results = await axe.run(container)
    expect(results.violations).toEqual([])
  })
})
