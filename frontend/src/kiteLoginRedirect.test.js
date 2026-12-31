import { expect, it } from 'vitest'
import { isKiteLoginRedirect } from './kiteLoginRedirect.js'

const local = { origin: 'http://127.0.0.1:5173', hostname: '127.0.0.1' }
const publicLocation = { origin: 'https://spicypips.com', hostname: 'spicypips.com' }
const callback = 'https://spicypips.com/api/auth/callback'

it('allows local login to use the configured public callback host for the authorization cookie', () => {
  expect(isKiteLoginRedirect('https://spicypips.com/api/auth/authorize?flow=test', callback, local)).toBe(true)
  expect(isKiteLoginRedirect('/api/auth/authorize?flow=test', undefined, local)).toBe(true)
  expect(isKiteLoginRedirect('http://127.0.0.1:8000/api/auth/authorize?flow=test', undefined, local)).toBe(true)
  expect(isKiteLoginRedirect('https://spicypips.com/api/auth/authorize?flow=test', callback, publicLocation)).toBe(true)
})

it.each(['https://untrusted.example/api/auth/authorize?flow=test',
  'http://spicypips.com/api/auth/authorize?flow=test',
  'https://spicypips.com/other?flow=test', 'https://user:password@spicypips.com/api/auth/authorize?flow=test',
  'javascript:alert(1)', '/api/auth/authorize', '//untrusted.example/api/auth/authorize?flow=test'])('rejects unsafe or mismatched login destinations', (value) => {
  expect(isKiteLoginRedirect(value, callback, local)).toBe(false)
})
