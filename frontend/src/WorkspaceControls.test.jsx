import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import HeaderStockSearch from './HeaderStockSearch.jsx'
import DismissibleNotice from './DismissibleNotice.jsx'
import DemoPortfolio from './DemoPortfolio.jsx'

it('searches company names as the user types and opens the matching purchase', async () => {
  const stock = { symbol: 'AAA', company_name: 'Alpha industries' }
  const onBuy = vi.fn(), onDetail = vi.fn()
  render(<HeaderStockSearch stocks={[stock]} onBuy={onBuy} onDetail={onDetail} />)
  await userEvent.click(screen.getByRole('button', { name: 'Search stocks' }))
  await userEvent.type(screen.getByRole('searchbox'), 'alpha')
  expect(screen.getByRole('status')).toHaveTextContent('1 match')
  await userEvent.click(screen.getByRole('button', { name: 'Buy AAA in demo' }))
  expect(onBuy).toHaveBeenCalledWith(stock)
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Search stocks' }))
  await userEvent.type(screen.getByRole('searchbox'), 'unknown')
  expect(screen.getByRole('status')).toHaveTextContent('No matching stocks')
  fireEvent.keyDown(screen.getByRole('searchbox'), { key: 'Escape' })
  expect(screen.getByRole('button', { name: 'Search stocks' })).toHaveFocus()
})

it('dismisses an alert and shows a subsequent message', async () => {
  const view = render(<DismissibleNotice><p role="alert">First error</p></DismissibleNotice>)
  await userEvent.click(screen.getByRole('button', { name: 'Dismiss alert' }))
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  view.rerender(<DismissibleNotice><p role="alert">Another error</p></DismissibleNotice>)
  expect(screen.getByRole('alert')).toHaveTextContent('Another error')
})

it('refreshes portfolio prices from Kite and keeps holdings visible on failure', async () => {
  const initial = { holdings_value: 100, invested_value: 100, orders: [{ id: 'one', symbol: 'AAA', status: 'open',
    quantity: 1, entry_price: 100, mark_price: 100, stop_loss: 90, effective_target: 120 }] }
  let fail = false
  const request = vi.fn(async (path) => {
    if (path !== '/api/demo-portfolio/refresh') return initial
    if (fail) throw new Error('Live prices unavailable')
    return { ...initial, holdings_value: 103, unrealized_return_pct: 3, prices_refreshed_at: '2026-11-16T10:00:00+05:30',
      orders: [{ ...initial.orders[0], mark_price: 103 }] }
  })
  render(<DemoPortfolio request={request} stocks={[]} onBuy={vi.fn()} />)
  await screen.findByText('AAA')
  await userEvent.click(screen.getByRole('button', { name: 'Refresh prices' }))
  expect(request).toHaveBeenCalledWith('/api/demo-portfolio/refresh', { method: 'POST' })
  expect(await screen.findByRole('status')).toHaveTextContent('Prices refreshed')
  expect(screen.getAllByText('+3.00%')).toHaveLength(2)
  fail = true
  await userEvent.click(screen.getByRole('button', { name: 'Refresh prices' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Live prices unavailable')
  expect(screen.getAllByText('+3.00%')).toHaveLength(2)
  await userEvent.click(screen.getByRole('button', { name: 'Dismiss alert' }))
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})
