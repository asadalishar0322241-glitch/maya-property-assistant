import { useState } from 'react'
import { api } from './api'
import { ContactFields, PropertyCard, Price, Status, bedLabel, listingLabel, useLoad, useMarket } from './common'

const AREA_PHOTOS = {
  'Dubai Marina': '/images/area-marina.webp',
  JVC: '/images/area-jvc.webp',
  'Business Bay': '/images/area-business-bay.webp',
  Downtown: '/images/area-downtown.webp',
}

export function Home({ openChat }) {
  const market = useMarket()
  const listings = useLoad('/api/properties')
  return (
    <>
      <section className="hero">
        <div className="wrap">
          <h1>Find your next home in {market.city}</h1>
          <p>Browse sample homes to rent or buy, or tell Maya what you need.</p>
          <div className="actions">
            <button className="button accent" onClick={openChat}>Chat with Maya</button>
            <a className="button light" href="#/properties">Browse properties</a>
          </div>
        </div>
      </section>
      <section className="wrap">
        <h2>Explore areas</h2>
        <div className="areas">
          {market.areas.map((area) => {
            const count = listings.data?.filter((p) => p.area === area).length
            return (
              <a className="area" key={area} href={`#/properties?area=${encodeURIComponent(area)}`}>
                {AREA_PHOTOS[area] && <img src={AREA_PHOTOS[area]} alt="" loading="lazy" />}
                <span className="area-text">
                  <strong>{area}</strong>
                  {count !== undefined && <small>{count} {count === 1 ? 'home' : 'homes'}</small>}
                </span>
              </a>
            )
          })}
        </div>
        <h2>A few homes to start with</h2>
        <Status {...listings} />
        {listings.data && (
          <div className="grid">
            {listings.data.filter((p) => p.available).slice(0, 3).map((p) => <PropertyCard key={p.id} property={p} />)}
          </div>
        )}
      </section>
    </>
  )
}

const FILTERS = ['listing_type', 'area', 'property_type', 'min_price', 'max_price', 'bedrooms', 'bathrooms']

export function Properties({ query }) {
  const market = useMarket()
  // The URL holds the filters, so searches survive reloads and the back button.
  const params = new URLSearchParams(query)
  const clean = new URLSearchParams(FILTERS.flatMap((key) => (params.get(key) ? [[key, params.get(key)]] : [])))
  const listings = useLoad(`/api/properties?${clean}`)
  const [problem, setProblem] = useState('')

  function search(event) {
    event.preventDefault()
    const next = new URLSearchParams([...new FormData(event.target)].filter(([, value]) => value !== ''))
    const [min, max] = [next.get('min_price'), next.get('max_price')]
    if (min && max && Number(min) > Number(max)) return setProblem('Minimum price is higher than maximum price.')
    setProblem('')
    window.location.hash = `/properties?${next}`
  }

  const select = (name, label, options) => (
    <label>{label}
      <select name={name} defaultValue={clean.get(name) ?? ''}>
        <option value="">Any</option>
        {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </select>
    </label>
  )
  const price = (name, label) => (
    <label>{label} ({market.currency})
      <input name={name} type="number" min="0" max="1000000000" inputMode="numeric" defaultValue={clean.get(name) ?? ''} placeholder="Any" />
    </label>
  )

  return (
    <section className="wrap">
      <h1>Properties</h1>
      <form className="filters" onSubmit={search} key={clean.toString()}>
        {select('listing_type', 'Rent or sale', market.listing_types.map((t) => [t, listingLabel(t)]))}
        {select('area', 'Location', market.areas.map((a) => [a, a]))}
        {select('property_type', 'Property type', market.property_types.map((t) => [t, t]))}
        {select('bedrooms', 'Bedrooms', [0, 1, 2, 3, 4].map((n) => [n, bedLabel(n)]))}
        {select('bathrooms', 'Bathrooms', [1, 2, 3, 4].map((n) => [n, `${n}+`]))}
        {price('min_price', 'Min price')}
        {price('max_price', 'Max price')}
        <div className="actions">
          <button className="button">Search</button>
          <a className="link" href="#/properties">Clear</a>
        </div>
      </form>
      {problem && <p className="error" role="alert">{problem}</p>}
      <Status {...listings} />
      {listings.data?.length === 0 && (
        <div className="status"><p>No properties match these filters.</p><a className="button" href="#/properties">Clear filters</a></div>
      )}
      {listings.data?.length > 0 && (
        <>
          <p className="meta">{listings.data.length} found</p>
          <div className="grid">{listings.data.map((p) => <PropertyCard key={p.id} property={p} />)}</div>
        </>
      )}
    </section>
  )
}

export function Detail({ id, openChat }) {
  const { size_unit, viewing_word } = useMarket()
  const result = useLoad(`/api/properties/${encodeURIComponent(id)}`)
  const p = result.data
  if (!p) return <section className="wrap"><Status {...result} /><a className="link" href="#/properties">← All properties</a></section>
  return (
    <article className="wrap detail">
      <a className="link" href="#/properties">← All properties</a>
      <div className="photo">
        <img src={p.images[0]} alt={p.title} />
      </div>
      <div>
        <p className="tags">
          <span className="tag">{listingLabel(p.listing_type)}</span>
          <span className={p.available ? 'tag ok' : 'tag muted'}>{p.available ? 'Available' : 'Unavailable'}</span>
        </p>
        <h1>{p.title}</h1>
        <p className="meta">{p.area} · {p.property_type}</p>
        <Price property={p} />
        <dl className="facts">
          <div><dt>Bedrooms</dt><dd>{p.bedrooms === 0 ? 'Studio' : p.bedrooms}</dd></div>
          <div><dt>Bathrooms</dt><dd>{p.bathrooms}</dd></div>
          <div><dt>Size</dt><dd>{p.size_sqft.toLocaleString('en-US')} {size_unit}</dd></div>
        </dl>
        <p>{p.description}</p>
        <div className="actions">
          {p.available && <a className="button accent" href={`#/viewing?property=${p.id}`}>Request a {viewing_word}</a>}
          <a className="button light" href={`#/contact?property=${p.id}`}>Ask a question</a>
          <button className="button light" onClick={openChat}>Chat with Maya</button>
        </div>
      </div>
    </article>
  )
}

export function Contact({ query }) {
  const propertyId = Number(new URLSearchParams(query).get('property')) || null
  const listings = useLoad('/api/properties')
  const subject = listings.data?.find((p) => p.id === propertyId)
  const [state, setState] = useState({})

  async function send(event) {
    event.preventDefault()
    const form = Object.fromEntries(new FormData(event.target))
    setState({ sending: true })
    try {
      const data = await api('/api/enquiries', { method: 'POST', body: { ...form, property_id: subject?.id ?? null } })
      setState({ done: data.message })
    } catch (error) {
      setState({ error: error.message })
    }
  }

  if (state.done) {
    return (
      <section className="wrap narrow status" role="status">
        <h1>Thank you</h1><p>{state.done}</p><a className="button" href="#/properties">Back to properties</a>
      </section>
    )
  }
  return (
    <section className="wrap narrow">
      <h1>Contact us</h1>
      {subject && <p className="meta">About: <strong>{subject.title}</strong></p>}
      <form className="form" onSubmit={send}>
        <ContactFields />
        <label>Message<textarea name="message" required minLength="2" maxLength="500" rows="4" /></label>
        {state.error && <p className="error" role="alert">{state.error}</p>}
        <button className="button" disabled={state.sending}>{state.sending ? 'Sending…' : 'Send message'}</button>
      </form>
    </section>
  )
}

export function Viewing({ query }) {
  const market = useMarket()
  const propertyId = Number(new URLSearchParams(query).get('property')) || 0
  const result = useLoad(`/api/properties/${propertyId}`)
  const [state, setState] = useState({})
  const p = result.data
  // Today in the market's time zone, whatever the visitor's clock says.
  const day = (offset) => new Date(Date.now() + market.utc_offset_hours * 3600e3 + offset * 86400e3).toISOString().slice(0, 10)

  async function send(event) {
    event.preventDefault()
    const form = Object.fromEntries(new FormData(event.target))
    setState({ sending: true })
    try {
      const data = await api('/api/viewings', { method: 'POST', body: { ...form, property_id: p.id } })
      setState({ done: data.message })
    } catch (error) {
      setState({ error: error.message })
    }
  }

  if (!p) return <section className="wrap"><Status {...result} /></section>
  if (state.done) {
    return (
      <section className="wrap narrow status" role="status">
        <h1>Request saved</h1><p>{state.done}</p><a className="button" href="#/dashboard">See it on your dashboard</a>
      </section>
    )
  }
  return (
    <section className="wrap narrow">
      <h1>Request a {market.viewing_word}</h1>
      <p className="meta"><strong>{p.title}</strong> · {p.area}</p>
      {!p.available ? <p className="error">This property is not available for {market.viewing_word}s.</p> : (
        <form className="form" onSubmit={send}>
          <label>Preferred date<input name="date" type="date" required min={day(0)} max={day(market.viewing_days_ahead)} /></label>
          <label>Preferred time ({market.city})
            <select name="time" required>{market.viewing_times.map((t) => <option key={t}>{t}</option>)}</select>
          </label>
          <ContactFields />
          {state.error && <p className="error" role="alert">{state.error}</p>}
          <button className="button" disabled={state.sending}>{state.sending ? 'Saving…' : 'Send request'}</button>
        </form>
      )}
    </section>
  )
}
