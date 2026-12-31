import { useState } from 'react'
import { api } from './api'
import { Price, Status, bedLabel, listingLabel, useLoad, useMarket } from './common'

const LEAD_STATUSES = ['New', 'Contacted', 'Qualified', 'Viewing Scheduled', 'Converted', 'Lost']
const VIEWING_STATUSES = ['Requested', 'Confirmed', 'Cancelled']
const STATS = [['properties', 'Properties'], ['leads', 'Leads (incl. samples)'], ['new_enquiries', 'New enquiries (incl. samples)'],
  ['qualified', 'Qualified leads (incl. samples)'], ['viewings', 'Viewing requests']]
const TABS = ['Leads', 'Viewings', 'Properties']

export default function Dashboard({ query }) {
  const mine = Number(new URLSearchParams(query).get('lead'))
  const summary = useLoad('/api/dashboard')
  const listings = useLoad('/api/properties')
  const [tab, setTab] = useState('Leads')
  const [problem, setProblem] = useState('')

  // Reload in place after a change, so the screen does not flash back to "Loading".
  const [fresh, setFresh] = useState({})
  const data = fresh.summary ?? summary.data
  const properties = fresh.listings ?? listings.data

  async function change(path, method, body) {
    setProblem('')
    try {
      await api(path, { method, body })
      const [s, l] = await Promise.all([api('/api/dashboard'), api('/api/properties')])
      setFresh({ summary: s, listings: l })
      return true
    } catch (error) {
      setProblem(error.message)
      return false
    }
  }

  if (!data || !properties) {
    return <section className="wrap"><Status {...(data ? listings : summary)} /></section>
  }
  return (
    <section className="wrap">
      <h1>Your dashboard</h1>
      <p className="notice">
        Only you can see your chat, leads, viewings and property changes. They are deleted after 24 hours.
        This demo has no login, so never enter real customer data.
      </p>
      <div className="stats">
        {STATS.map(([key, label]) => <div className="stat" key={key}><strong>{data.stats[key]}</strong><span>{label}</span></div>)}
      </div>
      <div className="tabs">
        {TABS.map((name) => <button key={name} aria-pressed={tab === name} onClick={() => setTab(name)}>{name}</button>)}
      </div>
      {problem && <p className="error" role="alert">{problem}</p>}
      {tab === 'Leads' && <Leads leads={data.leads} mine={mine} change={change} />}
      {tab === 'Viewings' && <Viewings viewings={data.viewings} change={change} />}
      {tab === 'Properties' && <Manage properties={properties} change={change} />}
    </section>
  )
}

function StatusSelect({ value, options, onChange, disabled }) {
  return (
    <label>Status
      <select value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => <option key={o}>{o}</option>)}
      </select>
    </label>
  )
}

function Leads({ leads, mine, change }) {
  const { currency } = useMarket()
  const own = leads.some((lead) => !lead.sample)
  const hint = !own && <p className="status" key="hint">No lead of yours yet. Chat with Maya, send a message or request a viewing.</p>
  return [hint, ...leads.map((lead) => (
    <article className={lead.id === mine ? 'panel mine' : 'panel'} key={lead.id}>
      <p className="tags">
        <span className={`tag ${lead.temperature.toLowerCase()}`}>{lead.temperature}</span>
        {lead.needs_human && <span className="tag">Human follow-up</span>}
        <span className={lead.sample ? 'tag muted' : 'tag ok'}>{lead.sample ? 'Sample' : 'Your lead'}</span>
      </p>
      <h3>{lead.name ?? 'Visitor (no contact details yet)'}</h3>
      <p className="meta">Why {lead.temperature.toLowerCase()}: {lead.temperature_reason}</p>
      <p>
        {[lead.phone, lead.email, lead.intent && listingLabel(lead.intent), lead.preferred_area,
          lead.budget && `Budget up to ${currency} ${lead.budget.toLocaleString('en-US')}`].filter(Boolean).join(' · ')}
      </p>
      {lead.property_id && <p><a href={`#/property/${lead.property_id}`}>{lead.property_title}</a></p>}
      {lead.requirements && <p className="meta">“{lead.requirements}”</p>}
      <StatusSelect value={lead.status} options={LEAD_STATUSES} disabled={lead.sample}
        onChange={(status) => change(`/api/leads/${lead.id}`, 'PATCH', { status })} />
    </article>
  ))]
}

function Viewings({ viewings, change }) {
  if (!viewings.length) return <p className="status">No viewing requests yet. Open a property to request one.</p>
  return viewings.map((v) => (
    <article className="panel" key={v.id}>
      <h3>{v.property_title}</h3>
      <p>{v.date} at {v.time} · {v.name} · {v.phone}</p>
      <StatusSelect value={v.status} options={VIEWING_STATUSES} disabled={v.status === 'Cancelled'}
        onChange={(status) => change(`/api/viewings/${v.id}`, 'PATCH', { status })} />
    </article>
  ))
}

function Manage({ properties, change }) {
  const [editing, setEditing] = useState(null) // a property, {} for new, or null
  if (editing) return <PropertyForm property={editing} change={change} close={() => setEditing(null)} />
  return (
    <>
      <p><button className="button" onClick={() => setEditing({})}>Add property</button></p>
      {properties.map((p) => (
        <article className="panel" key={p.id}>
          <h3><a href={`#/property/${p.id}`}>{p.title}</a></h3>
          <p className="meta">{listingLabel(p.listing_type)} · {p.area} · {bedLabel(p.bedrooms)}{!p.available && ' · Unavailable'}</p>
          <Price property={p} />
          <div className="actions">
            <button className="button light small" onClick={() => setEditing(p)}>Edit</button>
            <button className="button danger small"
              onClick={() => window.confirm(`Delete “${p.title}” from your view?`) && change(`/api/properties/${p.id}`, 'DELETE')}>
              Delete
            </button>
          </div>
        </article>
      ))}
    </>
  )
}

function PropertyForm({ property, change, close }) {
  const market = useMarket()
  const [saving, setSaving] = useState(false)

  async function save(event) {
    event.preventDefault()
    const form = new FormData(event.target)
    const body = Object.fromEntries(form)
    for (const key of ['price', 'bedrooms', 'bathrooms', 'size_sqft']) body[key] = Number(body[key])
    body.available = form.has('available')
    setSaving(true)
    const saved = await change(property.id ? `/api/properties/${property.id}` : '/api/properties', property.id ? 'PUT' : 'POST', body)
    setSaving(false)
    if (saved) close()
  }

  const select = (name, label, options, text = (o) => o) => (
    <label>{label}
      <select name={name} defaultValue={property[name] ?? options[0]}>
        {options.map((o) => <option key={o} value={o}>{text(o)}</option>)}
      </select>
    </label>
  )
  const number = (name, label, min, max) => (
    <label>{label}<input name={name} type="number" required min={min} max={max} defaultValue={property[name] ?? ''} /></label>
  )
  return (
    <form className="form narrow" onSubmit={save}>
      <h2>{property.id ? 'Edit property' : 'Add property'}</h2>
      <label>Title<input name="title" required minLength="3" maxLength="160" defaultValue={property.title} /></label>
      {select('listing_type', 'Rent or sale', market.listing_types, listingLabel)}
      {select('property_type', 'Property type', market.property_types)}
      {select('area', 'Location', market.areas)}
      {number('price', `Price (${market.currency}, rent is per year)`, 1, 1000000000)}
      {number('bedrooms', 'Bedrooms (0 = studio)', 0, 20)}
      {number('bathrooms', 'Bathrooms', 0, 20)}
      {number('size_sqft', `Size (${market.size_unit})`, 1, 100000)}
      <label>Description<textarea name="description" required minLength="10" maxLength="1000" rows="4" defaultValue={property.description} /></label>
      <label className="check"><input type="checkbox" name="available" defaultChecked={property.available ?? true} />Available</label>
      <div className="actions">
        <button className="button" disabled={saving}>{saving ? 'Saving…' : 'Save'}</button>
        <button type="button" className="button light" onClick={close}>Cancel</button>
      </div>
    </form>
  )
}
