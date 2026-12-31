import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import InfoHelp from './InfoHelp.jsx'

const explanation = 'Profit factor compares money won with money lost in completed trades. For example, 2 means ₹2 won for every ₹1 lost.'

describe('Plain-language information inside cards', () => {
  it('keeps the trigger inside the card and opens a labelled explanation outside clipping containers', async () => {
    const user = userEvent.setup()
    const { container } = render(<article aria-label="Profit factor card" style={{ overflow: 'hidden' }}><h2>Profit factor</h2><InfoHelp title="Profit factor">{explanation}</InfoHelp><strong>2.00</strong></article>)
    const card = screen.getByRole('article', { name: 'Profit factor card' })
    const trigger = within(card).getByRole('button', { name: 'Explain Profit factor' })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    await user.click(trigger)
    const dialog = screen.getByRole('dialog', { name: 'Profit factor' })
    expect(dialog).toHaveAttribute('aria-modal', 'false')
    expect(within(dialog).getByText(explanation)).toBeVisible()
    expect(card).toContainElement(trigger)
    expect(container).not.toContainElement(dialog)
    expect(document.body).toContainElement(dialog)
    expect(dialog.contains(document.activeElement)).toBe(true)
  })

  it('closes with its close button and restores focus to the same card icon', async () => {
    const user = userEvent.setup()
    render(<InfoHelp title="Win rate">Out of 100 completed trades, this shows how many made a profit.</InfoHelp>)
    const trigger = screen.getByRole('button', { name: 'Explain Win rate' })
    await user.click(trigger)
    await user.click(screen.getByRole('button', { name: 'Close information' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    await waitFor(() => expect(trigger).toHaveFocus())
  })

  it('supports opening with Enter and closing with Escape', async () => {
    const user = userEvent.setup()
    render(<InfoHelp title="Risk and reward">A 2R target aims to gain twice the amount initially at risk.</InfoHelp>)
    const trigger = screen.getByRole('button', { name: 'Explain Risk and reward' })
    trigger.focus()
    await user.keyboard('{Enter}')
    expect(screen.getByRole('dialog', { name: 'Risk and reward' })).toBeVisible()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    await waitFor(() => expect(trigger).toHaveFocus())
  })

  it('dismisses by tapping outside without treating an explanation tap as dismissal', async () => {
    const user = userEvent.setup()
    render(<InfoHelp title="Stop loss">This is the planned exit price if the stock moves against the trade.</InfoHelp>)
    const trigger = screen.getByRole('button', { name: 'Explain Stop loss' })
    await user.click(trigger)
    const dialog = screen.getByRole('dialog', { name: 'Stop loss' })
    await user.click(within(dialog).getByText('This is the planned exit price if the stock moves against the trade.'))
    expect(dialog).toBeVisible()
    await user.click(document.body)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('does not submit a surrounding form or toggle the surrounding card', async () => {
    const user = userEvent.setup()
    const submit = vi.fn((event) => event.preventDefault())
    const toggleCard = vi.fn()
    render(<div onClick={toggleCard}><form onSubmit={submit}><article><InfoHelp title="Fees">An estimate of trading charges, applied to both entry and exit.</InfoHelp><button type="submit">Run analysis</button></article></form></div>)
    const trigger = screen.getByRole('button', { name: 'Explain Fees' })
    expect(trigger).toHaveAttribute('type', 'button')
    await user.click(trigger)
    expect(screen.getByRole('dialog', { name: 'Fees' })).toBeVisible()
    expect(submit).not.toHaveBeenCalled()
    expect(toggleCard).not.toHaveBeenCalled()
  })

  it('keeps only one information dialog open when another card explanation is selected', async () => {
    const user = userEvent.setup()
    render(<><InfoHelp title="Win rate">The share of completed trades that made money.</InfoHelp><InfoHelp title="Profit factor">Total money won divided by total money lost.</InfoHelp></>)
    await user.click(screen.getByRole('button', { name: 'Explain Win rate' }))
    expect(screen.getByRole('dialog', { name: 'Win rate' })).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Explain Profit factor' }))
    await waitFor(() => expect(screen.getAllByRole('dialog')).toHaveLength(1))
    expect(screen.getByRole('dialog', { name: 'Profit factor' })).toBeVisible()
    expect(screen.queryByRole('dialog', { name: 'Win rate' })).not.toBeInTheDocument()
  })
})

it('closes only the explanation on Escape inside another dialog and leaves page scrolling unchanged', async () => {
  const user = userEvent.setup()
  const outerEscape = vi.fn()
  render(<section role="dialog" aria-label="Stock details" onKeyDown={(event) => { if (event.key === 'Escape') outerEscape() }}><InfoHelp title="Trade target">The planned higher exit price. Reaching it is not guaranteed.</InfoHelp></section>)
  const overflow = document.body.style.overflow
  await user.click(screen.getByRole('button', { name: 'Explain Trade target' }))
  expect(document.body.style.overflow).toBe(overflow)
  await user.keyboard('{Escape}')
  expect(screen.queryByRole('dialog', { name: 'Trade target' })).not.toBeInTheDocument()
  expect(screen.getByRole('dialog', { name: 'Stock details' })).toBeInTheDocument()
  expect(outerEscape).not.toHaveBeenCalled()
})
