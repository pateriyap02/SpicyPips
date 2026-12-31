import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import TradeStatus, { exitBadge } from './TradeStatus.jsx'

describe('trade exit badges', () => {
  it.each(['stop', 'stop_gap', 'breakeven_stop', 'breakeven_gap'])('shows SL for %s regardless of profit', (exit_reason) => {
    render(<TradeStatus trade={{ status: 'closed', exit_reason, net_pnl: 100 }} />)
    expect(screen.getByText('SL')).toHaveClass('trade-exit-badge', 'sl')
  })
  it.each(['original_target_stop', 'original_target_gap', 'original_target_return', 'original_target_return_gap', 'ambiguous_original_target_return', 'target', 'target_gap', 'extended_target', 'extended_target_gap', 'ambiguous_extended_target'])('shows TP for %s', (exit_reason) => {
    render(<TradeStatus trade={{ status: 'closed', exit_reason }} />)
    expect(screen.getByText('TP')).toHaveClass('trade-exit-badge', 'tp')
  })
  it('keeps open, pending and manual closures distinct from stop/target exits', () => {
    expect(exitBadge({ status: 'open', exit_reason: 'target' })).toBeNull()
    expect(exitBadge({ status: 'pending' })).toBeNull()
    expect(exitBadge({ status: 'closed', exit_reason: 'manual_close' })).toBeNull()
    render(<TradeStatus trade={{ status: 'open' }} />)
    expect(screen.getByText('open')).toHaveClass('history-status')
  })
})
