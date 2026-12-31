import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import SiteRoot from './SiteRoot.jsx'
import AsyncSection from './AsyncSection.jsx'
import './styles.css'
import './design-tokens.css'
import './surface-borders.css'
import './brand.css'
import './responsive.css'

createRoot(document.getElementById('root')).render(
  <StrictMode><SiteRoot /></StrictMode>,
)
