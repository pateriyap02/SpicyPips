import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const tokens = readFileSync(resolve(process.cwd(), 'src', 'design-tokens.css'), 'utf8')
const glass = readFileSync(resolve(process.cwd(), 'src', 'glass-ui.css'), 'utf8')
const legacyStart = glass.indexOf('.terminal-shell[data-theme="light"] :is(')
const legacyEnd = glass.indexOf('}', legacyStart) + 1
const legacyLightTextRule = glass.slice(legacyStart, legacyEnd)

function renderDateFixtures(theme) {
  document.body.innerHTML = `<main class="terminal-shell" data-theme="${theme}">
    <section class="stock-table-panel"><table class="stocks-table"><tbody><tr><td><time class="signal-date" dateTime="2026-11-06">6 Nov<small class="new-tag">NEW</small></time></td></tr></tbody></table>
      <button class="stock-name-button"><small class="mobile-signal-date signal-date">Signal 6 Nov</small></button>
    </section>
    <section class="stock-dialog"><div class="detail-signal-heading">Confirmed <time class="signal-date" dateTime="2026-11-06">6 Nov</time></div></section>
    <section class="history-panel"><div class="history-workspace"><table class="history-table"><tbody><tr><td><time class="signal-date" dateTime="2026-11-06">6 Nov 2026</time></td></tr></tbody></table></div></section>
  </main>`
}

const computed = (selector, property = 'color') => getComputedStyle(document.querySelector(selector))[property]
const luminance = (rgb) => rgb.match(/[\d.]+/g).slice(0, 3).map(Number).map((value) => {
  const channel = value / 255
  return channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4
}).reduce((sum, value, index) => sum + value * [.2126, .7152, .0722][index], 0)
const contrast = (foreground, background) => {
  const a = luminance(foreground), b = luminance(background)
  return (Math.max(a, b) + .05) / (Math.min(a, b) + .05)
}

describe('signal date readability', () => {
  const sheets = []

  beforeAll(() => {
    for (const css of [legacyLightTextRule, '.terminal-shell[data-theme="dark"] .history-workspace .history-table td{color:#afbed0}', tokens]) {
      const style = document.createElement('style')
      style.textContent = css
      document.head.append(style)
      sheets.push(style)
    }
  })
  afterAll(() => sheets.forEach((style) => style.remove()))

  it.each([
    ['light', 'rgb(52, 66, 88)', 'rgb(43, 90, 177)', 'rgb(239, 244, 255)', 'rgb(255, 255, 255)'],
    ['dark', 'rgb(212, 222, 232)', 'rgb(214, 231, 255)', 'rgb(38, 60, 85)', 'rgb(29, 43, 59)'],
  ])('%s theme keeps signal dates neutral and readable across views', (theme, dateColor, badgeColor, badgeBackground, surface) => {
    renderDateFixtures(theme)
    expect(computed('.stocks-table .signal-date')).toBe(dateColor)
    expect(computed('.mobile-signal-date')).toBe(dateColor)
    expect(computed('.detail-signal-heading .signal-date')).toBe(dateColor)
    expect(computed('.history-table .signal-date')).toBe(dateColor)
    expect(computed('.signal-date .new-tag')).toBe(badgeColor)
    expect(computed('.signal-date .new-tag', 'backgroundColor')).toBe(badgeBackground)
    expect(contrast(dateColor, surface)).toBeGreaterThanOrEqual(4.5)
    expect(contrast(badgeColor, badgeBackground)).toBeGreaterThanOrEqual(4.5)
    expect(document.querySelector('.stocks-table .signal-date')).toHaveAttribute('dateTime', '2026-11-06')
    expect(document.querySelector('.stocks-table .signal-date')).toHaveTextContent('6 Nov')
  })
})
