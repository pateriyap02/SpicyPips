import json
from pathlib import Path

import breakout_algo as algo
from trade_management import BREAKEVEN_TARGET_FRACTION, TARGET_EXTENSION_FRACTION


def test_guide_fallback_thresholds_match_owning_strategy_code():
    defaults = json.loads(Path('backend/strategy_guide_defaults.json').read_text())
    assert defaults['strategy'] == vars(algo.StrategyConfig())
    assert defaults['break_even_fraction'] == BREAKEVEN_TARGET_FRACTION
    assert defaults['extension_fraction'] == TARGET_EXTENSION_FRACTION
    args = algo.build_parser().parse_args([])
    assert defaults['market_close'] == args.market_close
    assert defaults['signal_sessions'] == args.signal_days
    assert defaults['history_days'] == args.history_days
