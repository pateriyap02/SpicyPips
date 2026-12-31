"""Shared causal daily-bar management for every stock and setup.

Two admissible OHLC paths are evaluated. Where their outcomes differ, the
requested policy selects the adverse/favorable current-bar result and flags the
uncertainty. No future candle is used to choose a path.
"""
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR

LEGACY_MANAGEMENT_RULE_VERSION = 'half-target-breakeven-v2'
ORIGINAL_TARGET_STOP_RULE_VERSION = 'original-target-protection-v3'
ENTRY_CAPPED_STOP_RULE_VERSION = 'entry-capped-stop-v4'
MANAGEMENT_RULE_VERSION = 'target-extension-at-80pct-v5'
# Retain the old import name for stored-report and caller compatibility.
BREAKEVEN_RULE_VERSION = MANAGEMENT_RULE_VERSION
BREAKEVEN_TARGET_FRACTION = 0.5
TARGET_EXTENSION_FRACTION = 0.8


def halfway_trigger(entry, target, tick):
    entry, target, tick = map(lambda value: Decimal(str(value)), (entry, target, tick))
    if tick <= 0 or target == entry:
        raise ValueError('The target must differ from entry and tick size must be positive.')
    half = entry + (target - entry) / 2
    rounding = ROUND_CEILING if target > entry else ROUND_FLOOR
    return float((half / tick).to_integral_value(rounding=rounding) * tick)


def managed_bar(candle, entry, initial_stop, target, trigger, armed=False, policy='stop_first',
                extension_target=None, target_shift_armed=False, *, protect_original_target=False,
                original_target_return_exit=True, extension_trigger_fraction=TARGET_EXTENSION_FRACTION,
                original_target_reached=None):
    if policy not in {'stop_first', 'target_first'}:
        raise ValueError('Unknown daily-bar ordering policy.')

    direction = 1 if target > entry else -1
    extension_trigger = float(Decimal(str(entry)) + Decimal(str(extension_trigger_fraction)) *
                              (Decimal(str(target)) - Decimal(str(entry))))

    def reached_favorable(price, level):
        return price >= level if direction > 0 else price <= level

    def crossed_stop(price, level):
        return price <= level if direction > 0 else price >= level

    def tighter_stop(stop):
        return max(entry, stop) if direction > 0 else min(entry, stop)

    if extension_target is not None and direction * (extension_target - target) <= 0:
        extension_target = None

    def path(points):
        active = armed
        stop = tighter_stop(initial_stop) if active else initial_stop
        shifted = target_shift_armed and extension_target is not None
        original_reached = target_shift_armed if original_target_reached is None else original_target_reached
        if shifted and protect_original_target:
            stop = max(stop, target) if direction > 0 else min(stop, target)
        active_target = extension_target if shifted else target
        result = {'exit_price': None, 'exit_reason': None, 'effective_stop_loss': stop,
                  'effective_target': active_target,
                  'breakeven_activated': active, 'activated_now': False, 'activation_at_open': False,
                  'original_target_stop_activated': shifted and protect_original_target,
                  'original_target_exit_activated': shifted and original_target_return_exit and original_reached,
                  'target_shift_trigger_price': extension_trigger,
                  'stop_adjustments': []}

        def move_stop(level, reason, at_open):
            nonlocal stop
            before = stop
            stop = max(stop, level) if direction > 0 else min(stop, level)
            result['effective_stop_loss'] = stop
            if stop != before:
                result['stop_adjustments'].append({'from_stop': before, 'to_stop': stop,
                    'trigger_price': level if reason == 'original_target' else trigger,
                    'reason': reason, 'at_open': at_open})

        def exit_at(price, reason):
            result.update(exit_price=price, exit_reason=reason)
            return result

        def activate(at_open=False):
            nonlocal active
            active = True
            move_stop(entry, 'breakeven', at_open)
            result.update(breakeven_activated=True,
                          activated_now=True, activation_at_open=at_open)

        def shift_target(at_open=False):
            nonlocal shifted, active_target
            shifted, active_target = True, extension_target
            result.update(effective_target=active_target, target_shift_activated=True,
                          target_shift_activated_now=True, target_shift_at_open=at_open)
            result['original_target_exit_activated'] = original_target_return_exit and original_reached
            if protect_original_target:
                move_stop(target, 'original_target', at_open)
                result['original_target_stop_activated'] = True

        def stop_reason(gap=False):
            if shifted and protect_original_target:
                return 'original_target_gap' if gap else 'original_target_stop'
            return ('breakeven_gap' if active else 'stop_gap') if gap else ('breakeven_stop' if active else 'stop')

        if crossed_stop(candle.open, stop):
            return exit_at(candle.open, stop_reason(gap=True))
        if shifted and original_target_return_exit and original_reached and crossed_stop(candle.open, target):
            return exit_at(candle.open, 'original_target_return_gap')
        if not shifted and extension_target is not None and reached_favorable(candle.open, extension_trigger):
            shift_target(at_open=True)
        if shifted and reached_favorable(candle.open, target):
            original_reached = True
            result['original_target_exit_activated'] = original_target_return_exit
        if reached_favorable(candle.open, active_target):
            return exit_at(active_target, 'extended_target_gap' if shifted else 'target_gap')
        if not active and trigger is not None and reached_favorable(candle.open, trigger):
            activate(at_open=True)
        previous = candle.open
        for price in points:
            favorable = price > previous if direction > 0 else price < previous
            adverse = price < previous if direction > 0 else price > previous
            if favorable:
                trigger_crossed = (previous < trigger <= price if direction > 0
                                   else previous > trigger >= price) if trigger is not None else False
                if not active and trigger_crossed and (extension_target is not None or not reached_favorable(price, target)):
                    activate()
                if not shifted and extension_target is not None and reached_favorable(price, extension_trigger):
                    shift_target()
                if shifted and reached_favorable(price, target):
                    original_reached = True
                    result['original_target_exit_activated'] = original_target_return_exit
                if reached_favorable(price, active_target):
                    return exit_at(active_target, 'extended_target' if shifted else 'target')
            elif adverse:
                if shifted and original_target_return_exit and original_reached and crossed_stop(price, target):
                    return exit_at(target, 'original_target_return')
                if crossed_stop(price, stop):
                    return exit_at(stop, stop_reason())
            previous = price
        return result

    low_first = path((candle.low, candle.high, candle.close))
    high_first = path((candle.high, candle.low, candle.close))
    signature = lambda row: (row['exit_price'], row['exit_reason'], row['effective_stop_loss'],
                             row['effective_target'], row['breakeven_activated'],
                             row.get('target_shift_activated', False))
    ambiguous = signature(low_first) != signature(high_first)
    score = lambda row: direction * (row['exit_price'] if row['exit_price'] is not None else candle.close)
    choose = min if policy == 'stop_first' else max
    chosen = dict(choose((low_first, high_first), key=score)) if ambiguous else dict(low_first)
    chosen['ambiguous'] = ambiguous
    if ambiguous and chosen['exit_reason'] is not None:
        chosen['exit_reason'] = 'ambiguous_' + chosen['exit_reason']
    chosen.setdefault('target_shift_activated', target_shift_armed)
    chosen.setdefault('target_shift_activated_now', False)
    chosen.setdefault('target_shift_at_open', False)
    return chosen
