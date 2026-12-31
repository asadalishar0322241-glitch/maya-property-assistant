import { useEffect, useRef, useState } from 'react'
import { api } from './api'
import { ContactFields, Price, useMarket } from './common'

const GREETING = {
  role: 'assistant',
  content: 'Hi, I’m Maya. Are you looking to rent or buy? Tell me the area, budget and bedrooms you have in mind.',
}

export default function Chat({ open, setOpen }) {
  const market = useMarket()
  const [messages, setMessages] = useState([GREETING])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [down, setDown] = useState(false)
  const [leadId, setLeadId] = useState(null)
  const [form, setForm] = useState(null) // null = closed, otherwise { error }
  const loaded = useRef(false)
  const end = useRef(null)
  const sending = useRef(false) // `busy` updates too late to stop a fast double click

  useEffect(() => {
    if (!open || loaded.current) return
    loaded.current = true
    api('/api/chat/history')
      .then((past) => past.length && setMessages((now) => [GREETING, ...past, ...now.slice(1)]))
      .catch(() => {})
    api('/api/dashboard').then((data) => setLeadId((id) => id ?? data.leads.find((lead) => !lead.sample)?.id ?? null)).catch(() => {})
  }, [open])

  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [messages, busy, open, leadId, form])

  async function send(event) {
    event.preventDefault()
    const message = text.trim()
    if (!message || sending.current) return
    sending.current = true
    setText('')
    setDown(false)
    setBusy(true)
    setMessages((now) => [...now, { role: 'user', content: message }])
    try {
      const data = await api('/api/chat', { method: 'POST', body: { message } })
      setDown(!data.available)
      if (data.lead_id) setLeadId(data.lead_id)
      setMessages((now) => [...now, { role: 'assistant', content: data.reply, properties: data.properties }])
    } catch (error) {
      if (error.status === 429) {
        setMessages((now) => [...now, { role: 'assistant', content: error.message }])
      } else {
        setDown(true)
        setMessages((now) => [...now, { role: 'assistant', content: 'Maya is unavailable right now.' }])
      }
    } finally {
      sending.current = false
      setBusy(false)
    }
  }

  async function saveDetails(event) {
    event.preventDefault()
    const body = Object.fromEntries(new FormData(event.target))
    try {
      const data = await api('/api/lead/contact', { method: 'POST', body })
      setLeadId(data.lead_id)
      setForm(null)
      setMessages((now) => [...now, { role: 'assistant', content: data.message }])
    } catch (error) {
      setForm({ error: error.message })
    }
  }

  if (!open) {
    return <button className="button accent chat-launch" onClick={() => setOpen(true)}>Chat with Maya</button>
  }
  // Links inside the chat close it on small screens, where it covers the page.
  const leave = () => window.innerWidth < 640 && setOpen(false)
  return (
    <section className="chat" aria-label="Chat with Maya">
      <header>
        <div><strong>Maya</strong><small>AI property assistant</small></div>
        <button className="close" onClick={() => setOpen(false)} aria-label="Close chat">×</button>
      </header>
      <div className="messages" aria-live="polite">
        {messages.map((m, i) => (
          <div key={i} className={`message ${m.role}`}>
            <p>{m.content}</p>
            {m.properties?.map((p) => (
              <a className="mini" key={p.id} href={`#/property/${p.id}`} onClick={leave}>
                <img src={p.images[0]} alt="" loading="lazy" />
                <span><strong>{p.title}</strong><Price property={p} /></span>
              </a>
            ))}
          </div>
        ))}
        {busy && <div className="message assistant"><p className="typing">Maya is typing…</p></div>}
        {down && (
          <div className="actions">
            <a className="button" href="#/properties" onClick={leave}>Search properties</a>
            <a className="button light" href="#/contact" onClick={leave}>Contact form</a>
          </div>
        )}
        {leadId && !form && (
          <div className="actions">
            <a className="button accent" href={`#/dashboard?lead=${leadId}`} onClick={() => setOpen(false)}>See your lead</a>
            <button className="button light" onClick={() => setForm({})}>Add my details</button>
            <a className="link" href="#/contact" onClick={leave}>Talk to a person</a>
          </div>
        )}
        {form && (
          <form className="form details" onSubmit={saveDetails}>
            <ContactFields />
            {form.error && <p className="error" role="alert">{form.error}</p>}
            <div className="actions">
              <button className="button">Save details</button>
              <button type="button" className="button light" onClick={() => setForm(null)}>Cancel</button>
            </div>
          </form>
        )}
        <div ref={end} />
      </div>
      <form onSubmit={send}>
        <input autoFocus value={text}onChange={(e) => setText(e.target.value)} maxLength="500" placeholder="Type your message" aria-label="Message" />
        <button className="button" disabled={busy || !text.trim()}>Send</button>
      </form>
      <p className="fine">{market.sample_details_hint}. Messages may be sent to an AI provider; a name and phone given for a {market.viewing_word} request are not.</p>
    </section>
  )
}
