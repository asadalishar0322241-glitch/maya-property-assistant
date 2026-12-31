import { createContext, useContext, useEffect, useState } from 'react'
import { api } from './api'

export const Market = createContext(null)
export const useMarket = () => useContext(Market)

export function useLoad(path) {
  const [state, setState] = useState({ loading: true })
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let current = true
    setState({ loading: true })
    api(path)
      .then((data) => current && setState({ data }))
      .catch((error) => current && setState({ error }))
    return () => { current = false }
  }, [path, attempt])
  return { ...state, retry: () => setAttempt((n) => n + 1) }
}

export function Status({ loading, error, retry }) {
  if (loading) return <p className="status" role="status"><span className="spinner" />Loading…</p>
  if (!error) return null
  return (
    <div className="status" role="alert">
      <p>{error.status === 404 ? 'We could not find that property.' : 'Something went wrong while loading.'}</p>
      {error.status !== 404 && <button className="button" onClick={retry}>Try again</button>}
    </div>
  )
}

export function Price({ property }) {
  const { currency, rent_period } = useMarket()
  return (
    <span className="price">
      {currency} {property.price.toLocaleString('en-US')}
      {property.listing_type === 'rent' && <small> / {rent_period === 'yearly' ? 'year' : rent_period}</small>}
    </span>
  )
}

export const listingLabel = (type) => (type === 'rent' ? 'For rent' : 'For sale')
export const bedLabel = (n) => (n === 0 ? 'Studio' : `${n} bed`)

export function PropertyCard({ property }) {
  const { size_unit } = useMarket()
  return (
    <a className="card" href={`#/property/${property.id}`}>
      <div className="photo">
        <img src={property.images[0]} alt="" loading="lazy" />
      </div>
      <div className="card-body">
        <p className="tags">
          <span className="tag">{listingLabel(property.listing_type)}</span>
          {!property.available && <span className="tag muted">Unavailable</span>}
        </p>
        <h3>{property.title}</h3>
        <p className="meta">{property.area} · {property.property_type}</p>
        <p className="meta">
          {bedLabel(property.bedrooms)} · {property.bathrooms} bath · {property.size_sqft.toLocaleString('en-US')} {size_unit}
        </p>
        <Price property={property} />
      </div>
    </a>
  )
}

export function ContactFields() {
  const { sample_details_hint } = useMarket()
  return (
    <>
      <p className="notice">{sample_details_hint}. This is a demo and no one will contact you.</p>
      <label>Name<input name="name" required minLength="2" maxLength="120" placeholder="Sample Visitor" /></label>
      <label>Phone<input name="phone" type="tel" required pattern="\+?[0-9 \(\)\-]{7,20}" placeholder="050 000 0000" /></label>
      <label>Email (optional)<input name="email" type="email" maxLength="254" placeholder="sample@example.com" /></label>
    </>
  )
}
