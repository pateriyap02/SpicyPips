import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import PortfolioReturnChart from './PortfolioReturnChart.jsx'

it('starts with an honest empty state before the first filled trade', () => {
  render(<PortfolioReturnChart portfolio={{ total_return_pct: null, return_history: [] }} />)
  expect(screen.getByText('Your return history starts after your first filled trade.')).toBeInTheDocument()
  expect(screen.queryByRole('img')).not.toBeInTheDocument()
  expect(screen.queryByRole('slider')).not.toBeInTheDocument()
})

it('plots one recorded point without inventing earlier history or a connecting line', () => {
  render(<PortfolioReturnChart portfolio={{ total_return_pct: 2, return_history: [{ date: '2026-11-16', return_pct: 2 }] }} />)
  const graph = screen.getByRole('img', { name: 'Whole portfolio return history' })
  expect(graph.querySelectorAll('circle')).toHaveLength(1)
  expect(graph.querySelector('path')).toBeNull()
  expect(screen.getByText('Tracking starts here. More points appear as new days are recorded.')).toBeInTheDocument()
  expect(screen.queryByRole('slider')).not.toBeInTheDocument()
})

it('lets users inspect recorded gains and losses while retaining the latest total', () => {
  render(<PortfolioReturnChart portfolio={{ total_return_pct: 3, return_history: [
    { date: '2026-11-14', return_pct: 1.5 }, { date: '2026-11-15', return_pct: -5 }, { date: '2026-11-16', return_pct: 3 },
  ] }} />)
  expect(screen.getByLabelText('Whole portfolio return +3.00%')).toHaveClass('positive')
  const slider = screen.getByRole('slider', { name: 'Inspect portfolio return history' })
  fireEvent.change(slider, { target: { value: '1' } })
  expect(slider).toHaveAttribute('aria-valuetext', '15 Nov 26: −5.00%')
  expect(screen.getByText('−5.00%')).toHaveClass('negative')
  expect(screen.getByLabelText('Whole portfolio return +3.00%')).toHaveTextContent('+3.00%')
  fireEvent.change(slider, { target: { value: '0' } })
  expect(screen.getByText('+1.50%')).toHaveClass('positive')
})
