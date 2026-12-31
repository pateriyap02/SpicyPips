import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import DemoPortfolio, { DemoPurchaseDialog } from './DemoPortfolio.jsx'

const stock = { symbol: 'AAA', company_name: 'Alpha', quote: { last_price: 100, as_of: '2026-11-15T10:00:00+05:30' }, signal: { stop_loss: 95, target: 115 } }
const empty = { holdings_value: 0, invested_value: 0, orders: [] }

describe('demo purchases', () => {
  it('prefills a stock plan and submits a simulated market buy with a unique retry key', async () => {
    const request = vi.fn().mockResolvedValue(empty)
    const purchased = vi.fn()
    render(<DemoPurchaseDialog stocks={[stock]} initialStock={stock} request={request} onClose={vi.fn()} onPurchased={purchased} />)
    expect(screen.getByRole('dialog', { name: 'Buy a stock' })).toBeInTheDocument()
    expect(screen.getByLabelText('Target price (₹)')).toHaveValue(115)
    expect(screen.getByLabelText('Stop loss (₹)')).toHaveValue(95)
    fireEvent.change(screen.getByRole('spinbutton', { name: 'Quantity' }), { target: { value: '3' } })
    const submit = screen.getByRole('button', { name: 'Place demo buy' })
    await waitFor(() => expect(submit).toBeEnabled())
    await userEvent.click(submit)
    const [path, options] = request.mock.calls.find(([, options]) => options?.method === 'POST')
    expect(path).toBe('/api/demo-portfolio/orders')
    expect(JSON.parse(options.body)).toMatchObject({ symbol: 'AAA', quantity: 3, order_type: 'market', limit_price: null, target_price: 115, stop_loss: 95, target_shift_after_first_target: true })
    expect(JSON.parse(options.body).client_order_id).toMatch(/^[a-f0-9-]{36}$/)
    expect(purchased).toHaveBeenCalledWith(empty)
  })

  it('exposes the limit price and reserves the requested entry value', async () => {
    const request = vi.fn().mockResolvedValue(empty)
    render(<DemoPurchaseDialog stocks={[stock]} initialStock={stock} request={request} onClose={vi.fn()} onPurchased={vi.fn()} />)
    await userEvent.click(screen.getByRole('radio', { name: 'Limit', exact: true }))
    fireEvent.change(screen.getByLabelText('Limit price (₹)'), { target: { value: '98' } })
    const submit = screen.getByRole('button', { name: 'Place demo limit buy' })
    await waitFor(() => expect(submit).toBeEnabled())
    expect(screen.getByText('Estimated order value')).toBeInTheDocument()
    await userEvent.click(submit)
    expect(JSON.parse(request.mock.calls.find(([path]) => path.endsWith('/orders'))[1].body)).toMatchObject({ order_type: 'limit', limit_price: 98 })
  })

  it('blocks invalid target or stop levels before submission', async () => {
    const request = vi.fn().mockResolvedValue(empty)
    render(<DemoPurchaseDialog stocks={[stock]} initialStock={stock} request={request} onClose={vi.fn()} onPurchased={vi.fn()} />)
    fireEvent.change(screen.getByLabelText('Stop loss (₹)'), { target: { value: '105' } })
    expect(await screen.findByText('Enter a whole-number quantity, a stop below the buy price and a target above it.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Place demo buy' })).toBeDisabled()
    expect(request.mock.calls.every(([, options]) => !options?.method)).toBe(true)
  })

  it('keeps the same order identifier when retrying an uncertain request', async () => {
    let attempts = 0
    const request = vi.fn(async (path) => {
      if (!path.endsWith('/orders')) return empty
      if (++attempts === 1) throw new Error('Connection interrupted. Retry.')
      return empty
    })
    render(<DemoPurchaseDialog stocks={[stock]} initialStock={stock} request={request} onClose={vi.fn()} onPurchased={vi.fn()} />)
    const submit = screen.getByRole('button', { name: 'Place demo buy' })
    await waitFor(() => expect(submit).toBeEnabled())
    await userEvent.click(submit)
    expect(await screen.findByRole('alert')).toHaveTextContent('Connection interrupted')
    await userEvent.click(submit)
    const calls = request.mock.calls.filter(([path]) => path.endsWith('/orders'))
    expect(calls).toHaveLength(2)
    expect(JSON.parse(calls[0][1].body).client_order_id).toBe(JSON.parse(calls[1][1].body).client_order_id)
  })
})

it('shows pending limit orders and updates balances after cancellation', async () => {
  const pending = { id: 'order1', symbol: 'AAA', quantity: 2, order_type: 'limit', limit_price: 95, stop_loss: 90, target_price: 110, status: 'pending' }
  const request = vi.fn(async (path) => path.endsWith('/cancel')
    ? { ...empty, orders: [{ ...pending, status: 'cancelled', reason: 'Cancelled by you.' }] }
    : { ...empty, available_cash: 99810, reserved_cash: 190, orders: [pending] })
  render(<DemoPortfolio stocks={[stock]} request={request} onBuy={vi.fn()} />)
  await userEvent.click(await screen.findByRole('button', { name: 'Expand pending order AAA' }))
  await userEvent.click(screen.getByRole('button', { name: 'Cancel demo order AAA' }))
  await userEvent.click(await screen.findByRole('button', { name: 'Expand cancelled order AAA' }))
  expect(screen.getByText('Cancelled by you.')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Cancel demo order AAA' })).not.toBeInTheDocument()
  expect(request).toHaveBeenCalledWith('/api/demo-portfolio/orders/order1/cancel', { method: 'POST' })
})


it('shows holding periods and colors target/stop percentages from entry, including break-even', async () => {
  const first = { id: 'first', symbol: 'AAA', status: 'open', quantity: 1,
    entry_price: 100, mark_price: 120, stop_loss: 90, effective_target: 150, holding_days: 4 }
  const breakeven = { ...first, id: 'second', symbol: 'BBB', entry_price: 200, mark_price: 220,
    stop_loss: 190, effective_target: 260, breakeven_activated: true, holding_days: 1 }
  const closed = { ...first, id: 'closed', status: 'closed', exit_price: 110, exit_reason: 'target', holding_days: 5 }
  const pending = { id: 'limit', symbol: 'CCC', status: 'pending', quantity: 1,
    limit_price: 80, stop_loss: 72, target_price: 100 }
  const portfolio = { ...empty, orders: [first, breakeven, closed, pending], average_holding_days: 10 / 3,
    total_holding_days: 10, unrealized_return_pct: 5, realized_return_pct: -2 }
  render(<DemoPortfolio request={vi.fn().mockResolvedValue(portfolio)} onBuy={vi.fn()} />)
  await screen.findByRole('region', { name: 'Holdings 2' })
  expect(screen.getByText('Avg hold / trade').closest('article')).toHaveTextContent('3.3 days')
  expect(screen.getByText('Total holding days').closest('article')).toHaveTextContent('10 days')
  expect(within(screen.getByText('Open return').closest('article')).getByText('+5.00%')).toHaveClass('positive')
  expect(within(screen.getByText('Closed return').closest('article')).getByText('−2.00%')).toHaveClass('negative')
  for (const name of ['Expand holding AAA', 'Expand holding BBB', 'Expand pending order CCC', 'Expand completed trade AAA']) {
    await userEvent.click(screen.getByRole('button', { name }))
  }
  const holdings = screen.getByRole('region', { name: 'Holdings 2' })
  expect(within(holdings).getAllByText('Holding days')).toHaveLength(2)
  expect(within(holdings).getByText('4 days')).toBeInTheDocument()
  expect(within(holdings).getByText('1 day')).toBeInTheDocument()
  expect(within(holdings).getByText('+50.00%')).toHaveClass('positive')
  expect(within(holdings).getByText('−10.00%')).toHaveClass('negative')
  const zero = within(holdings).getByText('0.00%')
  expect(zero).not.toHaveClass('negative')
  expect(zero).not.toHaveClass('positive')
  const stopCell = within(holdings).getByRole('article', { name: 'AAA holding' }).querySelector('[data-label="Stop loss"]')
  expect(within(stopCell).getByText('₹90.00')).not.toHaveClass('negative')
  expect(within(screen.getByRole('region', { name: 'Pending limit buys 1' })).getByText('+25.00%')).toHaveClass('positive')
  expect(within(screen.getByRole('region', { name: 'Order history 1' })).getByText('5 days')).toBeInTheDocument()
})

it('updates percentage previews against the chosen limit price', async () => {
  render(<DemoPurchaseDialog stocks={[stock]} initialStock={stock} request={vi.fn()} onClose={vi.fn()} onPurchased={vi.fn()} />)
  expect(await screen.findByLabelText('+15.00% from entry')).toHaveClass('positive')
  expect(screen.getByLabelText('−5.00% from entry')).toHaveClass('negative')
  await userEvent.click(screen.getByRole('radio', { name: 'Limit', exact: true }))
  fireEvent.change(screen.getByLabelText('Limit price (₹)'), { target: { value: '98' } })
  expect(screen.getByLabelText('+17.35% from entry')).toHaveClass('positive')
  expect(screen.getByLabelText('−3.06% from entry')).toHaveClass('negative')
})

it('collapses every trade by default, preserves individual dropdown choices on refresh, and places the graph last', async () => {
  const holding = { id: 'holding', symbol: 'AAA', status: 'open', quantity: 1,
    entry_price: 100, mark_price: 102, stop_loss: 90, effective_target: 120, holding_days: 2 }
  const pending = { id: 'pending', symbol: 'BBB', status: 'pending', quantity: 1,
    limit_price: 90, stop_loss: 80, target_price: 110 }
  const closed = { ...holding, id: 'closed', symbol: 'CCC', status: 'closed', exit_price: 110, return_pct: 10, exit_reason: 'target' }
  const portfolio = { ...empty, orders: [holding, pending, closed], total_return_pct: 6,
    return_history: [{ date: '2026-11-16', return_pct: 6 }] }
  const request = vi.fn(async (path) => path.endsWith('/refresh')
    ? { ...portfolio, orders: [{ ...holding, mark_price: 103 }, pending, closed] } : portfolio)
  const view = render(<DemoPortfolio request={request} onBuy={vi.fn()} />)
  const holdings = await screen.findByRole('region', { name: 'Holdings 1' })
  for (const name of ['Expand holding AAA', 'Expand pending order BBB', 'Expand completed trade CCC']) {
    expect(screen.getByRole('button', { name })).toHaveAttribute('aria-expanded', 'false')
  }
  expect(within(holdings).queryByText('₹102.00')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Expand holding AAA' }))
  expect(within(holdings).getByText('₹102.00')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Collapse holding AAA' }))
  expect(screen.getByRole('button', { name: 'Expand holding AAA' })).toHaveAttribute('aria-expanded', 'false')
  expect(within(holdings).queryByText('₹102.00')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Expand pending order BBB' })).toHaveAttribute('aria-expanded', 'false')
  await userEvent.click(screen.getByRole('button', { name: 'Refresh prices' }))
  expect(screen.getByRole('button', { name: 'Expand holding AAA' })).toHaveAttribute('aria-expanded', 'false')
  await userEvent.click(screen.getByRole('button', { name: 'Expand holding AAA' }))
  expect(within(holdings).getByText('₹103.00')).toBeInTheDocument()
  expect(view.container.querySelector('.demo-portfolio').lastElementChild).toBe(screen.getByRole('region', { name: 'Portfolio return history' }))
})
