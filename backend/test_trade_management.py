import pytest

import breakout_algo as algo
from backend.backtest import BacktestRequest, analyze, simulate_trade
from backend.test_backtests import DAY, bar, signal
from trade_management import LEGACY_MANAGEMENT_RULE_VERSION, MANAGEMENT_RULE_VERSION, managed_bar


@pytest.mark.parametrize('breakeven', [False, True])
@pytest.mark.parametrize('policy', ['stop_first', 'target_first'])
@pytest.mark.parametrize('short', [False, True])
def test_extension_protects_original_target_independently_of_break_even(breakeven, policy, short):
    reflect = lambda value: 200 - value if short else value
    def candle(opening, high, low, close):
        return algo.Candle(DAY, reflect(opening), reflect(low if short else high),
                           reflect(high if short else low), reflect(close), 100)
    args = [reflect(100), reflect(95), reflect(110), reflect(105) if breakeven else None]
    activated = managed_bar(candle(111, 113, 111, 112), *args, policy=policy, extension_target=reflect(120))
    assert activated['exit_price'] is None
    assert activated['effective_stop_loss'] == reflect(100 if breakeven else 95)
    assert not activated['original_target_stop_activated']
    assert activated['original_target_exit_activated']
    assert activated['breakeven_activated'] is breakeven
    returned = managed_bar(candle(112, 115, 109, 111), *args, armed=breakeven,
        policy=policy, extension_target=reflect(120), target_shift_armed=True)
    assert returned['exit_price'] == reflect(110)
    assert returned['exit_reason'] == 'original_target_return'
    assert not returned['ambiguous']


@pytest.mark.parametrize('opening', [110, 108, 90])
def test_return_stop_gaps_fill_at_open_before_later_extended_target(opening):
    result = managed_bar(algo.Candle(DAY, opening, 125, min(opening, 89), 120, 100),
        100, 95, 110, 105, armed=True, extension_target=120, target_shift_armed=True)
    assert result['exit_price'] == opening
    assert result['exit_reason'] == ('breakeven_gap' if opening <= 100 else 'original_target_return_gap')


def test_reaching_the_extended_target_closes_before_a_later_reversal():
    result = managed_bar(algo.Candle(DAY, 112, 122, 111, 112, 100),
        100, 95, 110, None, extension_target=120, target_shift_armed=True)
    assert result['exit_price'] == 120 and result['exit_reason'] == 'extended_target'


@pytest.mark.parametrize('policy,expected', [('stop_first', 110), ('target_first', 120)])
def test_same_bar_return_and_extended_target_use_requested_ordering(policy, expected):
    result = managed_bar(algo.Candle(DAY, 112, 122, 108, 115, 100),
        100, 95, 110, None, policy=policy, extension_target=120, target_shift_armed=True)
    assert result['exit_price'] == expected and result['ambiguous']


@pytest.mark.parametrize('scenario', ['6.1 resistance breakout', '6.2 bullish retest',
    '6.2 above-resistance range breakout', '6.3 support range breakout'])
def test_all_setups_account_for_return_exit_and_preserve_initial_risk(scenario):
    setup = {**signal(), 'scenario': scenario, 'Target price': '107.50', 'risk_reward': 1.5}
    bars = [bar(0), bar(1, o=100, h=104, l=99, c=102),
        bar(2, o=108, h=109, l=108, c=108.5),
        bar(3, o=109, h=109.8, l=107, c=108), bar(4, o=109, h=112, l=108, c=111)]
    request = BacktestRequest(symbol='AAA', quantity=10, fee_bps=10,
        strategy={'breakeven_at_half_target': False, 'target_shift_after_first_target': True})
    trade, _, exit_index = simulate_trade(bars, 0, setup, request, .05)
    assert exit_index == 3 and trade['exit_price'] == 107.5
    assert trade['exit_reason'] == 'original_target_return'
    assert trade['effective_stop_loss'] == 95 and trade['effective_target'] == 110
    assert trade['risk_amount'] == 50 and trade['planned_reward_risk'] == 1.5
    assert trade['fees'] == pytest.approx(2.075)
    assert trade['net_pnl'] == pytest.approx(72.925)
    assert trade['return_pct'] == pytest.approx(7.2925)
    assert trade['stop_adjustments'] == []  # Target extension cannot move the risk stop.
    report = analyze(bars, {'symbol': 'AAA', 'tick_size': .05}, request, DAY, bars[-1].date, signals=[(0, setup)])
    assert report['management_rule_version'] == MANAGEMENT_RULE_VERSION
    assert report['summary']['original_target_stop_exits'] == 1
    assert report['summary']['net_pnl'] == pytest.approx(72.925)
    assert report['realized_pnl_curve'][-1]['date'] == bars[3].date.isoformat()
    legacy, _, old_exit_index = simulate_trade(bars, 0, setup, request, .05,
        management_rule_version=LEGACY_MANAGEMENT_RULE_VERSION)
    assert old_exit_index == 4 and legacy['exit_price'] == 110


def test_signal_observation_uses_the_same_return_stop_rule():
    bars = [bar(0, c=100), bar(1, o=111, h=113, l=111, c=112),
            bar(2, o=112, h=115, l=109, c=111)]
    tracking = algo.observe_managed_signal(bars, 0, 95, 110, enabled=False,
                                          target_shift_enabled=True, extension_target=120)
    assert tracking['effective_stop_loss'] == 95
    assert tracking['original_target_exit_activated']
    assert not tracking['original_target_stop_activated']
    assert tracking['observed_outcome'] == 'original target return exit after extension'
    assert tracking['outcome_date'] == bars[2].date.isoformat()


@pytest.mark.parametrize('extension', [None, 110, 109])
def test_no_eligible_extension_keeps_the_first_target_exit(extension):
    result = managed_bar(algo.Candle(DAY, 100, 112, 99, 111, 100),
                         100, 95, 110, None, extension_target=extension)
    assert result['exit_price'] == 110 and result['exit_reason'] == 'target'
    assert not result['original_target_stop_activated']


def test_eighty_percent_extension_does_not_exit_before_original_target_is_reached():
    before = managed_bar(algo.Candle(DAY, 100, 107.99, 99, 107, 100),
                         100, 95, 110, None, extension_target=120)
    assert not before['target_shift_activated']
    at_trigger = managed_bar(algo.Candle(DAY, 108, 109, 107, 108, 100),
                            100, 95, 110, None, extension_target=120)
    assert at_trigger['target_shift_activated']
    assert at_trigger['target_shift_trigger_price'] == 108
    assert at_trigger['effective_stop_loss'] == 95
    assert not at_trigger['original_target_exit_activated']
    assert at_trigger['exit_price'] is None
    below_original = managed_bar(algo.Candle(DAY, 107, 109, 106, 108, 100),
        100, 95, 110, None, extension_target=120, target_shift_armed=True, original_target_reached=False)
    assert below_original['exit_price'] is None
    reached = managed_bar(algo.Candle(DAY, 110, 112, 110, 111, 100),
        100, 95, 110, None, extension_target=120, target_shift_armed=True, original_target_reached=False)
    # Either OHLC ordering may return to 110 after first reaching it.
    assert reached['original_target_exit_activated']
    returned = managed_bar(algo.Candle(DAY, 109, 109, 109, 109, 100),
        100, 95, 110, None, extension_target=120, target_shift_armed=True, original_target_reached=True)
    assert returned['exit_price'] == 109
    assert returned['exit_reason'] == 'original_target_return_gap'
    assert returned['effective_stop_loss'] == 95


def test_halfway_break_even_stays_independent_of_eighty_percent_extension():
    half = managed_bar(algo.Candle(DAY, 105, 107, 104, 106, 100),
                       100, 95, 110, 105, extension_target=120)
    assert half['breakeven_activated'] and half['effective_stop_loss'] == 100
    assert not half['target_shift_activated']
    extension = managed_bar(algo.Candle(DAY, 108, 109, 107, 108, 100),
                            100, 95, 110, 105, armed=True, extension_target=120)
    assert extension['target_shift_activated'] and extension['effective_stop_loss'] == 100
    assert extension['exit_price'] is None
