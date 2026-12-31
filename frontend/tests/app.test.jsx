// The API is replaced by a fake fetch: these test what the screens do with each answer.
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import Chat from '../src/Chat'
import Dashboard from '../src/Dashboard'
import { Market } from '../src/common'
import market from '../../backend/app/market.json'
import { Contact, Home, Properties, Viewing } from '../src/pages'

const HOME = {
  id: 4, title: 'JVC Test Home', property_type: 'Apartment', listing_type: 'rent', area: 'JVC', price: 70000,
  bedrooms: 1, bathrooms: 1, size_sqft: 700, description: 'A test home.', available: true, images: ['/x.svg'],
}
const LEAD = {
  id: 7, name: 'Sample Visitor', phone: '050 000 0000', email: null, property_id: null, property_title: null,
  preferred_area: 'JVC', budget: 90000, intent: 'rent', requirements: null, status: 'New', temperature: 'Warm',
  temperature_reason: 'Gave a budget', needs_human: false,
}
const BOARD = { stats: { properties: 1, leads: 1, new_enquiries: 1, qualified: 0, viewings: 0 }, leads: [LEAD], viewings: [] }

let routes, calls
const reply = (body, status = 200) => ({ ok: status < 400, status, json: async () => body })

beforeEach(() => {
  localStorage.setItem('maya_session', 'test-session')
  Element.prototype.scrollIntoView = () => {}
  calls = []
  routes = { 'GET /api/properties': reply([HOME]), 'GET /api/dashboard': reply(BOARD), 'GET /api/chat/history': reply([]) }
  vi.stubGlobal('fetch', async (path, options) => {
    const key = `${options.method} ${path.split('?')[0]}`
    calls.push({ key, path, body: options.body && JSON.parse(options.body), headers: options.headers })
    const answer = routes[key]
    if (!answer) return reply({ detail: 'missing' }, 404)
    if (answer instanceof Error) throw answer
    return Array.isArray(answer) ? answer.shift() : answer
  })
})
afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

const show = (ui) => render(<Market.Provider value={market}>{ui}</Market.Provider>)
const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } })
const click = (name) => fireEvent.click(screen.getByRole('button', { name }))

test('search shows results and sends the URL filters', async () => {
  show(<Properties query="area=JVC&max_price=90000&junk=1" />)
  expect(await screen.findByText('JVC Test Home')).toBeTruthy()
  expect(calls[0].path).toBe('/api/properties?area=JVC&max_price=90000')
  expect(calls[0].headers['X-Session-ID']).toBe('test-session')
})

test('search has an empty state and refuses a reversed price range', async () => {
  routes['GET /api/properties'] = reply([])
  show(<Properties query="" />)
  expect(await screen.findByText('No properties match these filters.')).toBeTruthy()
  type(/Min price/, '10')
  type(/Max price/, '5')
  click('Search')
  expect(screen.getByRole('alert').textContent).toContain('Minimum price is higher')
})

test('a failed load offers a retry that works', async () => {
  routes['GET /api/properties'] = [reply({}, 500), reply([HOME])]
  show(<Properties query="" />)
  fireEvent.click(await screen.findByRole('button', { name: 'Try again' }))
  expect(await screen.findByText('JVC Test Home')).toBeTruthy()
})

test('an expired session is replaced once', async () => {
  routes['GET /api/properties'] = [reply({ detail: 'expired' }, 401), reply([HOME])]
  routes['POST /api/session'] = reply({ session_id: 'fresh' }, 201)
  show(<Properties query="" />)
  await screen.findByText('JVC Test Home')
  expect(calls.at(-1).headers['X-Session-ID']).toBe('fresh')
})

async function chat(message) {
  show(<Chat open setOpen={() => {}} />)
  type('Message', message)
  click('Send')
}

test('chat shows the reply, listings and the lead button', async () => {
  routes['POST /api/chat'] = reply({ reply: 'One match.', available: true, properties: [HOME], lead_id: 7 })
  await chat('Rent in JVC')
  expect(await screen.findByText('One match.')).toBeTruthy()
  expect(screen.getByText('JVC Test Home')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'See your lead' }).getAttribute('href')).toBe('#/dashboard?lead=7')
})

test('chat offers search and contact when the server is unreachable', async () => {
  routes['POST /api/chat'] = new TypeError('Failed to fetch')
  await chat('Hello')
  expect(await screen.findByText('Maya is unavailable right now.')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Search properties' })).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Contact form' })).toBeTruthy()
})

test('chat rate limit shows the server message', async () => {
  routes['POST /api/chat'] = reply({ detail: 'Too many requests.' }, 429)
  await chat('Hello')
  expect(await screen.findByText('Too many requests.')).toBeTruthy()
})

test('contact form asks for sample details, sends and confirms', async () => {
  routes['POST /api/enquiries'] = reply({ message: 'Saved for follow-up.' }, 201)
  show(<Contact query="property=4" />)
  await screen.findByText('JVC Test Home')
  expect(screen.getByText(/Please use sample details/)).toBeTruthy()
  type('Name', 'Sample Visitor')
  type('Phone', '050 000 0000')
  type('Message', 'Hello there')
  click('Send message')
  expect(await screen.findByText('Saved for follow-up.')).toBeTruthy()
  expect(calls.at(-1).body.property_id).toBe(4)
})

test('viewing request shows the server refusal', async () => {
  routes['GET /api/properties/4'] = reply(HOME)
  routes['POST /api/viewings'] = reply({ detail: 'You already have a viewing request at that date and time.' }, 409)
  show(<Viewing query="property=4" />)
  await screen.findByText('JVC Test Home')
  type('Preferred date', new Date(Date.now() + 3 * 86400e3).toISOString().slice(0, 10))
  type('Name', 'Sample Visitor')
  type('Phone', '050 000 0000')
  click('Send request')
  expect((await screen.findByRole('alert')).textContent).toContain('already have a viewing request')
})

test('dashboard shows the lead and updates its status', async () => {
  routes['PATCH /api/leads/7'] = { ok: true, status: 204 }
  show(<Dashboard query="lead=7" />)
  expect(await screen.findByText('Your lead')).toBeTruthy()
  expect(screen.getByText('Why warm: Gave a budget')).toBeTruthy()
  type('Status', 'Qualified')
  await waitFor(() => expect(calls.find((c) => c.key === 'PATCH /api/leads/7').body).toEqual({ status: 'Qualified' }))
})

test('dashboard edits a property', async () => {
  routes['PUT /api/properties/4'] = reply({ ...HOME, price: 75000 })
  show(<Dashboard query="" />)
  fireEvent.click(await screen.findByRole('button', { name: 'Properties' }))
  click('Edit')
  type(/^Price/, '75000')
  click('Save')
  await waitFor(() => expect(calls.find((c) => c.key === 'PUT /api/properties/4')?.body.price).toBe(75000))
})

test('see your lead closes the chat', async () => {
  routes['POST /api/chat'] = reply({ reply: 'Noted.', available: true, properties: [], lead_id: 7 })
  const setOpen = vi.fn()
  show(<Chat open setOpen={setOpen} />)
  fireEvent.click(await screen.findByRole('link', { name: 'See your lead' }))
  expect(setOpen).toHaveBeenCalledWith(false)
})

test('dashboard badges sample leads and keeps yours first', async () => {
  routes['GET /api/dashboard'] = reply({ ...BOARD, leads: [LEAD, { ...LEAD, id: -1, name: 'Sample Renter One', sample: true }] })
  show(<Dashboard query="" />)
  await screen.findByText('Your lead')
  const cards = screen.getAllByRole('article').map((card) => card.textContent)
  expect(cards[0]).toContain('Your lead')
  expect(cards[1]).toContain('Sample Renter One')
  expect(screen.getAllByLabelText('Status')[1].disabled).toBe(true)
})

test('area cards show counts from the database and open the filtered list', async () => {
  routes['GET /api/properties'] = reply([HOME])
  show(<Home openChat={() => {}} />)
  const card = await screen.findByRole('link', { name: new RegExp(`${HOME.area}.*1 home`) })
  expect(card.getAttribute('href')).toBe(`#/properties?area=${encodeURIComponent(HOME.area)}`)
})
