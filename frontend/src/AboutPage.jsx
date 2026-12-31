import { useEffect, useState } from 'react'
import BrandLogo from './BrandLogo.jsx'
import SiteHeaderActions from './AboutLink.jsx'
import { useAppTheme } from './theme.js'
import './about.css'

const SUPPORT_UPI_ID = '6386621811@slc'

const audience = [
  { number: '01', title: 'New to market analysis', text: 'You do not need to spend your day decoding charts to understand what a setup is asking you to review.' },
  { number: '02', title: 'Short on time', text: 'Made with busy schedules in mind, for people who cannot watch a screen throughout the day.' },
  { number: '03', title: 'Starting with modest capital', text: 'A research space for people who want to be thoughtful about how much they put at risk.' },
  { number: '04', title: 'Working, studying, caring', text: 'Doctors, students and working professionals deserve room for a life beyond the charts.' },
]

const principles = [
  { number: 'A', title: 'Know the setup', text: 'Review the signal and its stated entry, stop and target levels before deciding what to do.' },
  { number: 'B', title: 'Keep risk in view', text: 'No market approach removes risk. The aim is to make assumptions visible and avoid treating a trade as a sure thing.' },
  { number: 'C', title: 'Think steadily', text: 'The idea is measured participation in the market and India’s growth, not chasing a single big win.' },
]

export default function AboutPage() {
  const theme = useAppTheme()
  const [copyStatus, setCopyStatus] = useState('')
  useEffect(() => { document.title = 'About Us · Spicy Pips' }, [])

  async function copyUpiId() {
    try {
      if (!navigator.clipboard?.writeText) throw new Error('Clipboard unavailable')
      await navigator.clipboard.writeText(SUPPORT_UPI_ID)
      setCopyStatus('UPI ID copied.')
    } catch {
      setCopyStatus('Select the UPI ID and copy it manually.')
    }
  }

  return <div className="app-shell about-shell" data-theme={theme}>
    <a className="about-skip-link" href="#about-main">Skip to About Us content</a>
    <header className="topbar about-topbar">
      <a className="brand" href="/" aria-label="Spicy Pips home"><BrandLogo /></a>
      <SiteHeaderActions><a href="/">Sign in</a></SiteHeaderActions>
    </header>

    <nav className="about-section-nav" aria-label="About Us sections">
      <a href="#who">Who it’s for</a>
      <a href="#strategy">Our approach</a>
      <a href="#author">The author</a>
    </nav>

    <main id="about-main" className="about-main">
      <section className="about-hero" aria-labelledby="about-title">
        <figure className="about-portrait">
          <figcaption><h2 className="about-author-note">The author’s note</h2></figcaption>
          <div className="about-portrait-glow" aria-hidden="true" />
          <div className="about-portrait-frame">
            <img src="/about/pratham-pateriya.jpg" alt="The Spicy Pips author standing beneath warm lights" fetchPriority="high" />
            <div className="about-portrait-nameplate"><span>The author</span><strong>Pratham Pateriya</strong></div>
          </div>
        </figure>
        <div className="about-hero-copy">
          <h1 id="about-title">The market never sleeps.<br /><span>You don’t have to <em>watch it.</em></span></h1>
          <p>Spicy Pips is for people with limited time, market-analysis experience or capital to spare—and a life beyond the charts. The aim is a more thoughtful way to take part in the market.</p>
          <div className="about-hero-actions">
            <a className="about-primary-link" href="#strategy">See the approach <span aria-hidden="true">↗</span></a>
            <a className="about-secondary-link" href="#author">Meet the author</a>
          </div>
          <div className="about-hero-proof" role="group" aria-label="About the author">
            <span><b>5 yrs</b> in Indian &amp; forex markets</span>
            <span><b>MBBS</b> student at IMS BHU</span>
          </div>
        </div>
      </section>

      <section className="about-audience about-section" id="who" aria-labelledby="who-title">
        <div className="about-section-heading">
          <span className="about-kicker">WHO IT’S FOR</span>
          <h2 id="who-title">Made for people whose day is already full.</h2>
          <p>Spicy Pips began with a simple thought: learning about the market should not have to become a second job.</p>
        </div>
        <div className="about-audience-grid">
          {audience.map((item) => <article className="about-audience-card" key={item.number}>
            <span className="about-card-number">{item.number}</span>
            <h3>{item.title}</h3>
            <p>{item.text}</p>
          </article>)}
          <article className="about-day-card">
            <div className="about-day-copy"><span className="about-kicker">A FULL LIFE, TOO</span><h3>For the hours you spend away from the screen.</h3><p>Whether you’re working, studying or caring for others, your market research should fit around your day.</p></div>
            <div className="about-candle-mark" aria-hidden="true"><i /><i /><i /><i /><i /><span /></div>
          </article>
        </div>
      </section>

      <section className="about-approach about-section" id="strategy" aria-labelledby="strategy-title">
        <div className="about-approach-intro">
          <span className="about-kicker">OUR APPROACH</span>
          <h2 id="strategy-title">A measured way to participate.</h2>
          <p>The author’s goal is modest, consistent progress and a share in India’s growth. That is an intention—not a promise of profit or protection from loss.</p>
        </div>
        <div className="about-principles">
          {principles.map((item) => <article className="about-principle" key={item.number}>
            <span className="about-principle-mark" aria-hidden="true">{item.number}</span>
            <div><h3>{item.title}</h3><p>{item.text}</p></div>
          </article>)}
        </div>
        <p className="about-risk-note"><span aria-hidden="true">!</span><span><b>Markets can go down as well as up.</b> Trading in Indian and forex markets involves risk, including the loss of capital. Past profits do not predict future results.</span></p>
      </section>

      <section className="about-author about-section" id="author" aria-labelledby="author-title">
        <div className="about-author-card">
          <div className="about-author-card-top"><img className="about-author-orbit" loading="lazy" decoding="async" src="/about/pratham-pateriya.jpg" alt="Portrait of Pratham Pateriya" /><div><b>Pratham Pateriya</b><span>Spicy Pips author · Medical student</span></div></div>
          <div className="about-author-facts">
            <div><b>5 yrs</b><span>in Indian and forex markets, across different segments</span></div>
            <div><b>MBBS</b><span>currently pursuing it at IMS BHU</span></div>
            <div><b>Personal</b><span>market experience built as a hobby</span></div>
          </div>
          <p className="about-author-attribution">The background and experience here are shared by the author.</p>
        </div>
        <div className="about-author-story">
          <span className="about-kicker">THE AUTHOR</span>
          <h2 id="author-title">A medical student with five years in the markets.</h2>
          <p>The author is currently pursuing MBBS at IMS BHU and has spent around five years in Indian and forex markets across different segments, as a hobby.</p>
          <p>He says his personal market activity has generated consistent six-digit profits. That is a personal account of past results, not an audited performance record or an indication of what anyone else may earn.</p>
          <p>Spicy Pips was built out of interest and to fill a gap the author saw: a clearer starting point for people with limited time, knowledge or capital to put toward market analysis.</p>
          <blockquote>If you can’t watch the screen all day, you shouldn’t have to.</blockquote>
        </div>
      </section>

      <section className="about-support about-section" id="support" aria-labelledby="support-title">
        <figure className="about-support-qr">
          <a href="/about/support-upi-qr.png" target="_blank" rel="noopener noreferrer" aria-label="Open the full-size UPI payment QR code"><img src="/about/support-upi-qr.png" alt="UPI payment QR code for Pratham Kumar Pateriya" width="400" height="496" loading="lazy" /></a>
          <figcaption>Scan with your UPI app</figcaption>
        </figure>
        <div className="about-support-copy">
          <span className="about-kicker">INDEPENDENTLY RUN</span><h2 id="support-title">Buy me a coffee.</h2>
          <p>Spicy Pips is independently funded. If the site is useful to you, you can help cover its running costs with a coffee.</p>
          <p>Scan the QR code or copy the UPI ID into your payment app.</p>
          <div className="about-upi-details">
            <label htmlFor="support-upi-id">UPI ID</label>
            <div className="about-upi-copy-row"><input id="support-upi-id" value={SUPPORT_UPI_ID} readOnly onFocus={(event) => event.target.select()} /><button type="button" onClick={copyUpiId} aria-label="Copy UPI ID">{copyStatus === 'UPI ID copied.' ? 'Copied' : 'Copy'}</button></div>
            <p className="about-upi-recipient">Account holder: Pratham Kumar Pateriya</p>
            <p className="about-upi-copy-status" role="status" aria-live="polite">{copyStatus}</p>
          </div>
        </div>
      </section>

      <footer className="about-footer">
        <a className="about-footer-brand" href="/" aria-label="Spicy Pips home"><BrandLogo /></a>
        <p><b>Please read.</b> Spicy Pips shares educational content and personal experience. It is not investment advice. Trading involves risk, including loss of capital; past profits do not guarantee future results.</p>
        <a href="/" className="about-footer-home">Return to Spicy Pips <span aria-hidden="true">↗</span></a>
        <span className="about-copyright">© 2026 Spicy Pips · Indian equity and forex research</span>
      </footer>
    </main>
  </div>
}
