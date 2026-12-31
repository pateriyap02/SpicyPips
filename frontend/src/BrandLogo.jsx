export default function BrandLogo({ className = '' }) {
  return <span className={`spicy-pips-brand ${className}`.trim()}>
    <img className="spicy-pips-brand-icon" src="/brand/spicy-pips-icon.png" alt="" aria-hidden="true" />
    <img className="spicy-pips-brand-light" src="/brand/spicy-pips-wordmark-light.png" alt="Spicy Pips" />
    <img className="spicy-pips-brand-dark" src="/brand/spicy-pips-wordmark-dark.png" alt="" aria-hidden="true" />
  </span>
}
