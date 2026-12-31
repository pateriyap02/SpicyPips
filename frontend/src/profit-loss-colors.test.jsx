import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const source = Object.fromEntries(['terminal.css', 'history.css', 'market-ticker.css', 'design-tokens.css', 'glass-ui.css', 'HistoricalAnalysis.jsx', 'HistoricalTradeChart.jsx']
  .map((file) => [file, readFileSync(resolve(process.cwd(), 'src', file), 'utf8')]))

function wrapper(theme = 'light') {
  document.body.innerHTML = `<main class="terminal-shell" data-theme="${theme}">
    <section class="stock-table-panel"><span class="positive">+1%</span><span class="negative">−1%</span>
      <table class="stocks-table"><tbody><tr><td class="positive">+2%</td><td class="negative">−2%</td><td class="potential-left positive">+50.00%</td></tr></tbody></table>
      <span class="outcome-pill target_touched">Target reached</span><span class="outcome-pill stop_touched">Stop reached</span>
    </section>
    <section class="stock-dialog"><div class="trade-levels"><strong class="positive">+3%</strong><strong class="negative">−3%</strong></div></section>
    <section class="history-panel"><div class="history-workspace"><table class="history-table"><tbody><tr><td class="positive">+4</td><td class="negative">−4</td></tr></tbody></table></div>
      <div class="history-metrics"><strong class="positive">+5</strong><strong class="negative">−5</strong></div>
      <div class="history-chart-legend"><span class="positive">Profit</span><span class="negative">Loss</span></div>
      <div class="trade-chart-levels"><span class="target"><i></i></span><span class="stop"><i></i></span><span class="exit positive"><i></i></span><span class="exit negative"><i></i></span></div>
    </section>
    <section class="strategy-guide"><dl class="strategy-guide-example"><dd class="positive">+6</dd><dd class="negative">−6</dd></dl></section>
    <div class="market-ticker"><span class="market-ticker-item"><strong>₹100</strong><span class="market-ticker-change positive">+1.00%</span><span class="market-ticker-change negative">−1.00%</span></span></div>
  </main>`
  return document.querySelector('.terminal-shell')
}

const color = (selector, property = 'color') => getComputedStyle(document.querySelector(selector))[property]
const luminance = (rgb) => rgb.match(/[\d.]+/g).slice(0, 3).map(Number).map((value) => {
  const channel = value / 255
  return channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4
}).reduce((sum, value, index) => sum + value * [.2126, .7152, .0722][index], 0)
const contrast = (foreground, background) => {
  const a = luminance(foreground)
  const b = luminance(background)
  return (Math.max(a, b) + .05) / (Math.min(a, b) + .05)
}

describe('shared profit and loss colors', () => {
  const injectedStyles = []

  beforeAll(() => {
    const lightLegacyStyle = document.createElement('style')
    lightLegacyStyle.textContent = '.terminal-shell[data-theme="light"] .stock-table-panel :not(input):not(select):not(button):not(option):not(svg):not(path){color:#f2f5f7!important}.terminal-shell[data-theme="dark"] .history-workspace .history-table td{color:#afbed0}'
    document.head.append(lightLegacyStyle)
    injectedStyles.push(lightLegacyStyle)
    for (const file of ['design-tokens.css', 'market-ticker.css']) {
      const style = document.createElement('style')
      style.textContent = source[file]
      document.head.append(style)
      injectedStyles.push(style)
    }
  })
  afterAll(() => injectedStyles.forEach((style) => style.remove()))

  it.each([
    ['light', 'rgb(14, 134, 58)', 'rgb(203, 52, 115)'],
    ['dark', 'rgb(79, 237, 137)', 'rgb(220, 117, 160)'],
  ])('%s theme uses the shared gain and loss hues throughout', (theme, profit, loss) => {
    wrapper(theme)
    expect(color('.positive')).toBe(profit)
    expect(color('.stocks-table .positive')).toBe(profit)
    expect(color('.history-table .positive')).toBe(profit)
    expect(color('.trade-levels .positive')).toBe(profit)
    expect(color('.potential-left')).toBe(profit)
    expect(color('.history-metrics .positive')).toBe(profit)
    expect(color('.history-chart-legend .positive')).toBe(profit)
    expect(color('.strategy-guide-example .positive')).toBe(profit)
    expect(color('.outcome-pill.target_touched')).toBe(profit)
    expect(color('.negative')).toBe(loss)
    expect(color('.stocks-table .negative')).toBe(loss)
    expect(color('.history-table .negative')).toBe(loss)
    expect(color('.trade-levels .negative')).toBe(loss)
    expect(color('.history-metrics .negative')).toBe(loss)
    expect(color('.history-chart-legend .negative')).toBe(loss)
    expect(color('.strategy-guide-example .negative')).toBe(loss)
    expect(color('.outcome-pill.stop_touched')).toBe(loss)
    expect(color('.trade-chart-levels .target i', 'backgroundColor')).toBe(profit)
    expect(color('.trade-chart-levels .stop i', 'backgroundColor')).toBe(loss)
    expect(color('.trade-chart-levels .exit.positive i', 'backgroundColor')).toBe(profit)
    expect(color('.trade-chart-levels .exit.negative i', 'backgroundColor')).toBe(loss)
    const surface = theme === 'dark' ? 'rgb(29, 43, 59)' : 'rgb(255, 255, 255)'
    expect(contrast(profit, surface)).toBeGreaterThanOrEqual(4.5)
    expect(contrast(loss, surface)).toBeGreaterThanOrEqual(4.5)
    expect(source['terminal.css']).toContain('.stocks-table .positive{color:var(--myalgo-pnl-profit-text)}')
    expect(source['terminal.css']).toContain('.stocks-table .negative{color:var(--myalgo-pnl-loss-text)}')
    expect(source['history.css']).toContain('.trade-chart-levels .target i{background:var(--myalgo-pnl-profit-mark)}')
    expect(source['history.css']).toContain('.trade-chart-levels .stop i{background:var(--myalgo-pnl-loss-mark)}')
    expect(source['HistoricalAnalysis.jsx']).toContain('var(--myalgo-pnl-loss-mark)')
    expect(source['HistoricalAnalysis.jsx']).toContain('var(--myalgo-pnl-profit-mark)')
    expect(source['HistoricalTradeChart.jsx']).toContain('var(--myalgo-pnl-loss-mark)')
    expect(source['HistoricalTradeChart.jsx']).toContain('var(--myalgo-pnl-profit-mark)')
    expect(source['glass-ui.css']).toContain('.terminal-shell[data-theme="light"] :is(')
    expect(source['glass-ui.css']).toContain('#f2f5f7 !important')
  })

  it('keeps the ticker black with white quote text and green/red changes in both themes', () => {
    for (const theme of ['light', 'dark']) {
      wrapper(theme)
      expect(color('.market-ticker', 'backgroundColor')).toBe('rgb(0, 0, 0)')
      expect(color('.market-ticker-item strong')).toBe('rgb(255, 255, 255)')
      expect(color('.market-ticker-change.positive')).toBe('rgb(85, 209, 122)')
      expect(color('.market-ticker-change.negative')).toBe('rgb(255, 90, 95)')
    }
  })
})
