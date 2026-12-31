import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import market from '../../backend/app/market.json' // built in, so the page never waits for the server
import Chat from './Chat'
import { Market } from './common'
import Dashboard from './Dashboard'
import { Contact, Detail, Home, Properties, Viewing } from './pages'
import './styles.css'

function useRoute() {
  const read = () => window.location.hash.slice(1) || '/'
  const [route, setRoute] = useState(read)
  useEffect(() => {
    const change = () => { setRoute(read()); window.scrollTo(0, 0) }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])
  const [path, query = ''] = route.split('?')
  return { path, query }
}

function App() {
  const { path, query } = useRoute()
  const [chatOpen, setChatOpen] = useState(false)
  const openChat = () => setChatOpen(true)
  let page = <Home openChat={openChat} />
  if (path === '/properties') page = <Properties query={query} />
  else if (path.startsWith('/property/')) page = <Detail id={path.split('/')[2]} openChat={openChat} />
  else if (path === '/contact') page = <Contact query={query} />
  else if (path === '/viewing') page = <Viewing query={query} />
  else if (path === '/dashboard') page = <Dashboard query={query} />

  const link = (href, label) => (
    <a href={`#${href}`} aria-current={path === href ? 'page' : undefined}>{label}</a>
  )
  return (
    <Market.Provider value={market}>
      <header className="top">
        <div className="wrap bar">
          <a className="brand" href="#/">Maya<span>{market.agency}</span></a>
          <nav>{link('/', 'Home')}{link('/properties', 'Properties')}{link('/contact', 'Contact')}{link('/dashboard', 'Dashboard')}</nav>
        </div>
      </header>
      <main>{page}</main>
      <footer>
        <div className="wrap">Portfolio demo by Asad Ali. The agency and all listings are fictional, photos are illustrative.</div>
      </footer>
      <Chat open={chatOpen} setOpen={setChatOpen} />
    </Market.Provider>
  )
}

createRoot(document.getElementById('root')).render(<StrictMode><App /></StrictMode>)
