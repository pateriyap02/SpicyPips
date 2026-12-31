import { lazy } from 'react'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import AsyncSection from './AsyncSection.jsx'

it('shows a loading state until an optional section is downloaded', async () => {
  let finish
  const Section = lazy(() => new Promise((resolve) => { finish = resolve }))
  render(<AsyncSection label="historical analysis"><Section /></AsyncSection>)
  expect(screen.getByRole('status')).toHaveTextContent('Loading historical analysis')
  await act(async () => finish({ default: () => <h2>Historical data loaded</h2> }))
  expect(screen.getByRole('heading', { name: 'Historical data loaded' })).toBeInTheDocument()
})

it('recovers visibly from a failed section without exposing raw errors', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  function Broken() { throw new Error('private-stack-information') }
  render(<AsyncSection label="history"><Broken /></AsyncSection>)
  expect(screen.getByRole('alert')).toHaveTextContent('This section could not be loaded')
  expect(document.body).not.toHaveTextContent('private-stack-information')
  expect(screen.getByRole('button', { name: 'Reload page' })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Dismiss alert' }))
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Reload page' })).toBeInTheDocument()
})
