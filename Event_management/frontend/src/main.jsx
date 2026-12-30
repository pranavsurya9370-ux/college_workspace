import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/global.css'
import App from './App.jsx'
import { setStoredToken } from './services/api'

// A prior local Bearer token must never override the new HttpOnly session.
if (window.location.hash === '#workspace-session') {
  setStoredToken(null)
  window.history.replaceState(null, '', window.location.pathname)
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>
)
