import datetime as dt
from unittest.mock import patch

import pytest

import breakout_algo as algo
from backend.high_probability import HighProbabilityService, WeeklyManagement, SELECTION_POLICY
from backend.terminal import read_json
from trade_management import MANAGEMENT_RULE_VERSION


def report(service, management=None, **overrides):
    return {'settings': service.prescan_settings(management).model_dump(),
            'selection_policy': SELECTION_POLICY, 'management_rule_version': MANAGEMENT_RULE_VERSION,
            'universe': {'index': algo.UNIVERSE_NAME}, 'run_status': 'complete',
            'signals': [], 'checked_through': '2026-11-13', 'through': '2026-11-13', **overrides}


def test_successful_publication_retires_old_signals_and_preserves_other_variants_and_trade_logs(tmp_path):
    service = HighProbabilityService(None, tmp_path)
    old = service._store_prescan_snapshot(report(service, checked_through='2026-11-01'), 'old')
    other_management = WeeklyManagement(breakeven_at_half_target=False)
    other = service._store_prescan_snapshot(report(service, other_management), 'other')
    algo.write_json(service.prescan_cache_path(other_management), other)
    latest = service._store_prescan_snapshot(report(service), 'new')
    algo.write_json(service.prescan_cache_path(), latest)
    ledger = tmp_path / 'data_cache/backtests/jobs/private/result.json'
    algo.write_json(ledger, {'trades': [{'symbol': 'AAA'}]})
    service._prune_saved_signals(service.prescan_cache_path())
    folder = tmp_path / 'data_cache/high_probability/prescans'
    assert not (folder / f"{old['snapshot_id']}.json").exists()
    assert (folder / f"{latest['snapshot_id']}.json").exists()
    assert (folder / f"{other['snapshot_id']}.json").exists()
    assert read_json(ledger) == {'trades': [{'symbol': 'AAA'}]}


@pytest.mark.parametrize('state', ['partial', 'failed', 'running'])
def test_incomplete_fetch_does_not_delete_previous_saved_signals(tmp_path, state):
    service = HighProbabilityService(None, tmp_path)
    old = service._store_prescan_snapshot(report(service), 'old')
    latest = service._store_prescan_snapshot(report(service, run_status=state), 'new')
    algo.write_json(service.prescan_cache_path(), latest)
    service._prune_saved_signals(service.prescan_cache_path())
    assert (tmp_path / f"data_cache/high_probability/prescans/{old['snapshot_id']}.json").exists()


def test_failed_publication_keeps_previous_cache_and_saved_signals(tmp_path):
    service = HighProbabilityService(None, tmp_path)
    old = service._store_prescan_snapshot(report(service, checked_through='2026-11-01'), 'old')
    cache = service.prescan_cache_path()
    algo.write_json(cache, old)
    job_folder = service.jobs / ('a' * 32)
    algo.write_json(job_folder / 'job.json', {'state': 'complete', 'through': '2026-11-13',
        'request': service.prescan_settings().model_dump()})
    algo.write_json(job_folder / 'result.json', report(service, latest_trading_day='2026-11-13'))
    original_write = algo.write_json
    def fail_cache(path, value, **kwargs):
        if path == cache:
            raise OSError('Publication failed')
        original_write(path, value, **kwargs)
    with patch('backend.high_probability.latest_weekday_cutoff', return_value=dt.date(2026, 11, 13)), \
         patch('backend.high_probability.algo.write_json', side_effect=fail_cache):
        with pytest.raises(OSError):
            service.refresh_prescan(allow_start=False)
    assert read_json(cache) == old
    assert (tmp_path / f"data_cache/high_probability/prescans/{old['snapshot_id']}.json").exists()
