import guideDefaults from '../../backend/strategy_guide_defaults.json'
import weeklyDefaults from '../../backend/high_probability_defaults.json'
import balancedPreset from '../../backend/strategy_profiles/balanced.json'
import { useEffect, useId, useRef, useState } from 'react'

export default function StrategyGuide({ settings }) {
  const [expanded, setExpanded] = useState(false)
  const [labelRevealed, setLabelRevealed] = useState(false)
  const id = useId()
  const rootRef = useRef(null)
  const triggerRef = useRef(null)
  const cfg = { ...guideDefaults.strategy, ...settings }
  const format = (value) => new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(value)
  const n = (key) => format(cfg[key])
  const pct = (key) => `${format(cfg[key] * 100)}%`
  const half = guideDefaults.break_even_fraction * 100
  const extension = guideDefaults.extension_fraction * 100
  const scanWarmup = Math.max(cfg.atr_period + cfg.min_range_bars, cfg.comparison_period, 2 * cfg.swing_bars + cfg.min_touch_gap + 1)
  const analysisWarmup = cfg.reference_lookback + Math.max(cfg.atr_period, cfg.comparison_period) + 2 * cfg.swing_bars + cfg.min_touch_gap

  useEffect(() => {
    if (!expanded && !labelRevealed) return undefined
    function dismiss(event) {
      if (event.type === 'keydown' && event.key === 'Escape') {
        setExpanded(false)
        setLabelRevealed(false)
        triggerRef.current?.focus()
      } else if (event.type === 'pointerdown' && !rootRef.current?.contains(event.target)) {
        setExpanded(false)
        setLabelRevealed(false)
      }
    }
    document.addEventListener('keydown', dismiss)
    document.addEventListener('pointerdown', dismiss)
    return () => {
      document.removeEventListener('keydown', dismiss)
      document.removeEventListener('pointerdown', dismiss)
    }
  }, [expanded, labelRevealed])

  function toggleGuide(event) {
    if (event.detail > 0 && window.matchMedia?.('(hover: none)').matches && !labelRevealed) {
      setLabelRevealed(true)
      return
    }
    setExpanded((current) => !current)
  }

  return <div ref={rootRef} className={`strategy-help ${expanded ? 'is-open' : ''} ${labelRevealed ? 'label-revealed' : ''}`}>
    <button ref={triggerRef} type="button" className="strategy-help-toggle" aria-label="Strategy guide" aria-expanded={expanded} aria-controls={`${id}-content`} onClick={toggleGuide}>
      <span className="strategy-help-icon" aria-hidden="true"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d="M12 6v15M3 3h5a4 4 0 0 1 4 3 4 4 0 0 1 4-3h5v15h-5a4 4 0 0 0-4 3 4 4 0 0 0-4-3H3Z" /></svg></span>
      <span className="strategy-help-label" aria-hidden="true">Strategy guide</span>
    </button>
    <div id={`${id}-content`} className="strategy-help-popover" role="region" aria-label="Strategy guide" hidden={!expanded}>{expanded && <div className="strategy-guide-content">
      <div className="strategy-rulebook-heading"><div><span className="strategy-guide-step">STOCK SELECTION & TRADE MANAGEMENT</span><h2>How the algo works</h2></div><button type="button" className="strategy-rulebook-close" aria-label="Close strategy guide" onClick={() => { setExpanded(false); triggerRef.current?.focus() }}>✕</button></div>
      <p className="strategy-rulebook-intro">Rules below use this Selected stocks scan’s saved thresholds, or the code defaults until it loads. Weekly top-five selection has its own filters, listed separately. Exit rules describe new runs; older saved reports keep the rules used when they were made.</p>
      <p className="strategy-rulebook-status"><strong>This scan:</strong> break-even {cfg.breakeven_at_half_target ? 'On' : 'Off'} · target extension {cfg.target_shift_after_first_target ? 'On' : 'Off'} · target {cfg.target_mode === 'rr' ? `${n('reward_risk')}R` : cfg.target_mode}.</p>
      <ol className="strategy-rulebook">
        <li><h3>Market, timing and definitions</h3><ul>
          <li><strong>Long-only NSE cash shares</strong> from the Nifty Total Market universe. Only mapped stocks with sufficient usable daily history can qualify.</li>
          <li>Uses completed <strong>daily candles</strong>. Today’s candle is normally excluded before <strong>{guideDefaults.market_close} IST</strong>; weekends and holidays add no trading session.</li>
          <li><strong>Body</strong> = |close − open|; <strong>candle size</strong> = high − low. <strong>ATR{n('atr_period')}</strong> is the average true range of the previous {n('atr_period')} candles: each true range is the largest of high − low, |high − previous close|, and |low − previous close|.</li>
          <li>The scanner needs at least <strong>{scanWarmup + 1} daily candles</strong> to attempt a signal; historical analysis reserves <strong>{analysisWarmup} earlier candles</strong> for indicator warm-up.</li>
          <li>Average body and volume use the <strong>previous {n('comparison_period')} candles</strong>, excluding the signal candle. <strong>1R = entry − initial stop</strong> per share.</li>
        </ul></li>
        <li><h3>Build reliable support and resistance</h3><ul>
          <li>Looks back up to <strong>{n('reference_lookback')} candles</strong>. A swing high must exceed the previous {n('swing_bars')} highs and be at least as high as the next {n('swing_bars')}; a swing low uses the reverse comparisons. It becomes usable only after those later candles have completed, before the signal candle.</li>
          <li>A horizontal floor or ceiling needs <strong>at least 2 independent swing tests</strong>, separated by at least <strong>{n('min_touch_gap')} candles</strong>. Resistance uses the highest tested high; support uses the lowest tested low.</li>
          <li><strong>Touch tolerance = max({n('touch_atr')} × ATR, {pct('touch_pct')} of the previous close, 1 tick).</strong> Grouped test prices must stay within that tolerance of their average.</li>
          <li><strong>Near a level = max({n('near_atr')} × ATR, {pct('near_pct')} of the previous close, 1 tick).</strong> Trend lines use pairs among the latest {n('trend_anchors')} swing highs or lows, with the same minimum test gap and slope no greater than {n('max_slope_atr')} × ATR per candle.</li>
          <li>An unbroken resistance becomes invalid after an earlier close above it by more than the touch tolerance; support becomes invalid after an earlier close below it by more than that tolerance.</li>
        </ul></li>
        <li><h3>Find a qualifying pause or range</h3><ul>
          <li>Needs <strong>at least {n('min_range_bars')} consecutive candles</strong> before the signal. Each body must be <strong>≤ {n('short_body_atr')} × that candle’s own prior ATR</strong>.</li>
          <li>The fitted range height must be <strong>between 1 tick and {n('max_range_height_atr')} × the signal’s prior ATR</strong>. Horizontal ranges and parallel sloping ranges are tested; slope magnitude is capped at <strong>{n('max_slope_atr')} × ATR per candle</strong>.</li>
          <li>{cfg.max_range_bars ? <>Maximum range length: <strong>{n('max_range_bars')} candles</strong>.</> : <>There is <strong>no fixed maximum range length</strong> within the available lookback.</>} Longer qualifying ranges get priority. There is no separate minimum wick/body ratio or breakout-body/range-height ratio.</li>
        </ul></li>
        <li><h3>Require a strong bullish signal candle</h3><ul>
          <li><strong>All checks must pass:</strong> close &gt; open; body ≥ <strong>{n('body_multiple')} × prior {n('comparison_period')}-candle average body</strong>; volume ≥ <strong>{n('volume_multiple')} × prior {n('comparison_period')}-candle average volume</strong>; close − previous close ≥ <strong>{n('momentum_atr')} × ATR</strong>.</li>
          <li><strong>Breakout candle:</strong> body ≥ <strong>{pct('breakout_body_fraction')}</strong> of high − low, with the close at least <strong>{pct('breakout_close_position')}</strong> up from the low. At the default 75%, that means a close in the top 25%.</li>
          <li><strong>Bullish retest candle:</strong> the same strength, volume and daily-gain checks, but body ≥ <strong>{pct('retest_body_fraction')}</strong> and close at least <strong>{pct('retest_close_position')}</strong> up from the low. At the default 80%, that means a close in the top 20%.</li>
        </ul></li>
        <li><h3>Accept one of four price setups</h3><ul>
          <li><strong>Resistance breakout:</strong> the pause’s closes stay at or below a nearby, unbroken ceiling; at least one pause high is near it. The signal must close above both that ceiling and the projected top of the pause. A nearby horizontal ceiling takes priority over a sloping one.</li>
          <li><strong>Continuation breakout:</strong> a confirmed ceiling was crossed earlier, within <strong>{n('retest_window')} candles</strong>; every subsequent close holds at or above the broken level. Price pauses above it, then closes above both the local range top and the former ceiling.</li>
          <li><strong>Support breakout:</strong> the pause’s closes stay at or above an unbroken floor; at least one pause low is near it. The strong signal closes above the projected range top.</li>
          <li><strong>Bullish retest:</strong> after a confirmed ceiling was crossed within <strong>{n('retest_window')} candles</strong>, later closes keep holding it. The retest low is within touch tolerance of that level and the very bullish candle closes above it. A fresh range breakout is not required; choosing a range-based retest stop requires a valid local range after the earlier break.</li>
          <li>If setups compete on the same candle, priority is <strong>resistance → continuation → support → retest</strong>, then longer range, more recent reference test, and reference closer to the close. Only the first valid setup is kept.</li>
          <li><strong>Selected stocks:</strong> one latest valid signal per stock within the selected scan window (normally {guideDefaults.signal_sessions} trading sessions), ordered newest date first, then symbol alphabetically. This is separate from weekly historical-performance filtering.</li>
        </ul></li>
        <li><h3>Entry, initial stop and first target</h3><ul>
          <li><strong>Signal entry reference = signal-day close.</strong> Historical trades enter at the next traded session’s opening price, with configured slippage. Entry must be strictly above the stop and below the first target; otherwise that trade is skipped.</li>
          <li><strong>Range stop = projected range floor − max({n('stop_buffer_atr')} × ATR, 1 tick).</strong> This scan’s breakout stop mode is <strong>{cfg.stop_mode === 'candle' ? 'candle-based' : 'range-based'}</strong>.</li>
          <li><strong>Candle stop = signal close − 2 × (signal high − signal low).</strong> This scan’s direct-retest stop is <strong>{cfg.retest_stop === 'entry-candle' ? 'candle-based' : 'range-based'}</strong>. A stop must be positive and below the entry reference.</li>
          <li><strong>Fixed-R target = signal close + {n('reward_risk')} × (signal close − initial stop).</strong> This scan’s target mode is <strong>{cfg.target_mode}</strong>. Other supported modes choose the nearest valid resistance, prior swing high, or nearest of both above entry; if no eligible level exists, they fall back to the configured R multiple.</li>
          <li>Stops and level-based targets round <strong>down</strong> to the stock’s tick size; fixed-R targets round <strong>up</strong>. Historical entry fills round up, and exit fills round down after configured slippage.</li>
        </ul></li>
        <li><h3>Break-even, extension and closing the trade</h3><ul>
          <li><strong>Break-even, when On:</strong> after price reaches <strong>entry + {half}% × (first target − entry)</strong>, move the stop to entry. The trigger rounds up to a valid tick. The risk stop stays at its original level or at entry, <strong>never above entry</strong>.</li>
          <li><strong>Target extension, when On:</strong> after price reaches <strong>entry + {extension}% × (first target − entry)</strong>, extend once to the nearest eligible resistance or confirmed prior high more than 1 tick above the first target; otherwise try <strong>entry + 2 × initial risk</strong>.</li>
          <li>The replacement target must be <strong>strictly higher than the first target</strong>. If the first target is already 2R, the 2R fallback cannot extend it; a higher eligible level is needed.</li>
          <li><strong>Return-to-first-target exit:</strong> after an extended trade actually reaches its original target, a later return to that original target closes it as a <strong>TP exit</strong>. This is separate from the risk stop and works even with break-even Off. If price never reaches the original target, this return exit is not armed.</li>
          <li>Otherwise, close when the active stop or active target is touched. An opening gap below the stop or an armed original-target return level exits at that opening price. For a gap above the active target, the daily simulation caps the fill at the target.</li>
          <li>Daily candles do not reveal the exact order of touches. Historical analysis defaults to the <strong>adverse “stop first” outcome</strong> when the two valid daily price paths disagree; “target first” is an optional alternative. Unclear outcomes are flagged.</li>
          <li><strong>Example with both switches On:</strong> entry ₹100, stop ₹95, first target ₹110, eligible higher target ₹115. At ₹105 the stop becomes ₹100. At ₹108 the target changes to ₹115. After ₹110 is reached, a return to ₹110 closes the trade; the stop remains ₹100.</li>
        </ul></li>
        <li><h3>Extra rules for the automatic weekly top five</h3><ul>
          <li>Searches the most recent <strong>{weeklyDefaults.days} calendar days</strong> across the universe. Qualification uses trades that closed <strong>strictly before</strong> each signal date, with up to <strong>{weeklyDefaults.years} years</strong> of prior signal history. If unavailable, it tries 3, 2, 1 years, then the usable shorter history, labelled accordingly.</li>
          <li><strong>Every filter must pass:</strong> at least <strong>{weeklyDefaults.min_closed_trades} prior closed trades</strong>; prior win rate <strong>&gt; {weeklyDefaults.win_rate_above}%</strong>; profit factor <strong>&gt; {weeklyDefaults.profit_factor_above}</strong>; planned reward/risk <strong>≥ {weeklyDefaults.reward_risk}R</strong>. Filled trades use their actual planned entry ratio; pending trades use their signal ratio.</li>
          <li><strong>Qualifying win rate = (profitable + net break-even trades) ÷ closed trades × 100.</strong> Profit factor = total net profits ÷ total net losses; an undefined factor, including no prior losing trade, does not pass.</li>
          <li>Groups matching signals into <strong>Monday–Sunday weeks</strong> and keeps at most <strong>5 signals per week</strong>, ranked by higher qualifying win rate, more closed trades, higher profit factor, earlier signal date, then symbol. The same stock can qualify on different signal dates; five signals are not guaranteed.</li>
          <li>Weekly targets start at <strong>{weeklyDefaults.reward_risk}R</strong>; break-even and extension default <strong>On</strong>. Display sorting by holding time or win rate only reorders the selected five. Custom analysis uses its chosen filters instead of these fixed automatic defaults.</li>
          <li><details><summary>Optional experimental Balanced preset</summary><p>This is separate from the automatic weekly defaults. Its preset uses {balancedPreset.settings.days} calendar days, {balancedPreset.settings.years} years of history, win rate &gt; {balancedPreset.settings.win_rate_above}%, profit factor &gt; {balancedPreset.settings.profit_factor_above}, reward/risk ≥ {balancedPreset.settings.reward_risk}R and at least {balancedPreset.settings.min_closed_trades} prior closed trades. Fees are {balancedPreset.settings.fee_bps} bps and slippage {balancedPreset.settings.slippage_bps} bps; both management switches start Off. It is experimental and did not pass its saved validation. Editing custom filters overrides the preset.</p></details></li>
        </ul></li>
        <li><h3>Execution, costs and paper orders</h3><ul>
          <li>Historical analysis defaults to <strong>1 share, zero fees, zero slippage, and independent overlapping signals</strong>. One-position mode skips overlapping entries. With costs enabled, entry adds slippage, exit subtracts slippage, and the fee rate applies to both buy and sell values.</li>
          <li><strong>Demo buys are simulated:</strong> quantity must be a whole number from 1 to 1,000,000; target must be above the planned entry and stop below it. Market buys use a saved quote. Limit buys fill at an observed price at or below the limit; a fill outside the stop/target plan is cancelled.</li>
          <li>Paper-order checks use observed quotes while the portfolio is open, normally every <strong>15 seconds</strong>; Refresh prices requests Kite quotes. They cannot reconstruct price touches between observations. Target/stop fields and both management switches can be set in the purchase window; automatic suggestions use the signal plan when valid, otherwise a stop 5% below and a target 10% above the quote.</li>
          <li>The app screens and simulates trades; it does not submit broker buy/sell orders. Historical calculations use current index constituents, so past results can exclude former constituents. Each simulated trade exits its whole quantity at one exit. There is no fixed holding-day deadline or minimum rupee trading-volume filter. Quantities are chosen explicitly; the algo does not size trades from a portfolio risk budget.</li>
        </ul></li>
      </ol>
    </div>}</div>
  </div>
}
