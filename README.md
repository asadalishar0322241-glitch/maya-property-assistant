# Maya – AI Property Assistant

Public portfolio demo for a fictional agency, Palm Key Properties. All listings are made up.

FastAPI + SQLAlchemy backend, React + Vite frontend, any OpenAI-compatible model for the chat.

## The dashboard has no login

**Do not deploy this with real customer data until authentication and authorization are added.**

The demo relies on a random session ID per browser: each visitor sees only the sample listings and their own
chat, leads, viewing requests and property changes, all deleted after 24 hours. That keeps demo visitors apart.
It is not access control for a real agency.

## Run locally

Needs Python 3.12 and Node 22 or newer. From the project folder, in PowerShell:

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
npm --prefix frontend ci
Copy-Item backend\.env.example backend\.env   # skip if you already have one
```

Then run each of these in its own terminal and open http://localhost:5173:

```powershell
backend\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --port 8000
```

```powershell
npm --prefix frontend run dev
```

With no settings it uses a local SQLite file and the chat says Maya is unavailable. For the chat, set
`LLM_API_KEY`, `LLM_BASE_URL` and `LLM_MODEL` in `backend/.env`. For Groq's free tier:
`LLM_BASE_URL=https://api.groq.com/openai/v1`, `LLM_MODEL=openai/gpt-oss-120b`, `LLM_FALLBACK_MODELS=openai/gpt-oss-20b`
(each free model has its own daily limit, so the second takes over when the first runs out).

## Tests

```powershell
backend\.venv\Scripts\python -m pytest backend -c backend\pytest.ini
```

```powershell
npm --prefix frontend test
```

To run the backend tests on PostgreSQL, set `TEST_DATABASE_URL` to a **throwaway** database: every table in it
is dropped.

## Deploy (Vercel Hobby + Neon, both free)

Vercel Hobby is for personal, non-commercial use. Do not add a card or a paid service.

1. At neon.com, create a free project and copy the **pooled** connection string (its host contains `-pooler`).
2. At console.groq.com, create a free API key.
3. Put the project on GitHub (`git commit`, then push to a new repository). `.gitignore` keeps `.env` out.
4. At vercel.com, choose Add New → Project and import the repository. Keep the root folder and the "Other"
   preset; `vercel.json` supplies the build settings.
5. Before deploying, add `DATABASE_URL`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` and `LLM_FALLBACK_MODELS` under Environment
   Variables, then Deploy. Never put them in the code.

Tables and the 12 sample listings are created by the first request.

### Check after deploying

- `/api/health` returns `{"status":"ok"}` and `/properties` in the app (`/#/properties`) lists 12 homes.
- Ask Maya for a rental in JVC: the reply shows listing cards. Ask something unrelated to property.
- Send a viewing request, then find it on the dashboard with its Hot/Warm/Cold lead.
- Open the site in a private window: its dashboard must be empty.
- If something fails, read the function logs in the Vercel project.

## Known limitations

- Keyword filters for rule-changing and discriminatory requests are a first line only, not complete.
- The chat's figure check covers amounts of 10,000 and above, and accepts figures the visitor typed, so a
  model could wrongly agree with a price the visitor suggests. Listing cards always show database prices.
- Rate limits are per session and per address; someone using many addresses can use up the shared free AI quota.
- Expired data is deleted when a later request arrives, not on a timer.
- No photo uploads and no database migrations: a change to the tables needs a fresh database.

## Photos

All images in `frontend/public/images` are under the [Unsplash License](https://unsplash.com/license): free for
commercial and non-commercial use, no attribution required. Each photo page was checked on 31 December 2026; none
is Unsplash+. The licence does not cover trademarks, artworks or people shown inside a photo. The photos are
illustrative and do not show the fictional listings.

| File | Photographer | Source |
|---|---|---|
| `hero-dusk.webp`, `hero-dusk-mobile.webp` (home page, cropped) | [Mohammed Nasim](https://unsplash.com/@nasimgs) on Unsplash | [photo](https://unsplash.com/photos/silhouette-of-city-buildings-during-sunset-mYBW4f27CU8) |
| `area-marina.webp` (area card, cropped) | [Dawid Tkocz](https://unsplash.com/@dawidtkocz) on Unsplash | [photo](https://unsplash.com/photos/a-boat-sails-on-water-with-city-skyscrapers-at-sunset-fbv1cPWR1j0) |
| `area-business-bay.webp` (area card, cropped) | [Mohamed Reshad](https://unsplash.com/@richutriple7) on Unsplash | [photo](https://unsplash.com/photos/city-skyline-during-night-time-UaJVcPS-9Lw) |
| `area-downtown.webp` (area card, cropped) | [Sirav Talwar](https://unsplash.com/@sirav) on Unsplash | [photo](https://unsplash.com/photos/dubais-skyline-featuring-the-burj-khalifa-lMo2HjtoUpM) |
| `area-jvc.webp` (area card, cropped) | [natalienpngoc](https://unsplash.com/@natalienpngoc) on Unsplash | [photo](https://unsplash.com/photos/modern-townhouses-with-trees-and-colorful-foreground-UgIMFOlA_pk) |
| `property-01.jpg` | [@aquilionproperty](https://unsplash.com/@aquilionproperty) | [photo](https://unsplash.com/photos/a-kitchen-with-a-table-and-chairs-in-it-NoPzk4m4jHc) |
| `property-02.jpg` | [@patrickperkins](https://unsplash.com/@patrickperkins) | [photo](https://unsplash.com/photos/gray-fabric-loveseat-near-brown-wooden-table-3wylDrjxH-E) |
| `property-03.jpg` | [@akasm](https://unsplash.com/@akasm) | [photo](https://unsplash.com/photos/modern-living-room-with-white-sofa-and-artwork-5h_LuBDilto) |
| `property-04.jpg` | [@deborah_cortelazzi](https://unsplash.com/@deborah_cortelazzi) | [photo](https://unsplash.com/photos/tidy-room-filled-with-furnitures-gREquCUXQLI) |
| `property-05.jpg` | [@fromitaly](https://unsplash.com/@fromitaly) | [photo](https://unsplash.com/photos/beige-couch-and-armchair-tHkJAMcO3QE) |
| `property-06.jpg` | [@natalienpngoc](https://unsplash.com/@natalienpngoc) | [photo](https://unsplash.com/photos/modern-townhouses-with-trees-and-colorful-foreground-UgIMFOlA_pk) |
| `property-07.jpg` | [@jarson](https://unsplash.com/@jarson) | [photo](https://unsplash.com/photos/flat-screen-monitor-inside-room-jn7uVeCdf6U) |
| `property-08.jpg` | [@framesforyourheart](https://unsplash.com/@framesforyourheart) | [photo](https://unsplash.com/photos/brown-wooden-bed-frame-with-white-cover-beside-brown-wooden-nightstand-FqqiAvJejto) |
| `property-09.jpg` | [@dada_design](https://unsplash.com/@dada_design) | [photo](https://unsplash.com/photos/a-living-room-with-a-couch-and-a-table-9KGB4HspwsM) |
| `property-10.jpg` | [@spacejoy](https://unsplash.com/@spacejoy) | [photo](https://unsplash.com/photos/brown-wooden-round-table-with-chairs-RqO6kwm4tZY) |
| `property-11.jpg` | [@danrop](https://unsplash.com/@danrop) | [photo](https://unsplash.com/photos/a-living-room-with-a-large-window-AgK_XAqSbfk) |
| `property-12.jpg` | [@claybanks](https://unsplash.com/@claybanks) | [photo](https://unsplash.com/photos/modern-living-space-with-large-window-overlooking-nature-b6Bs19onFtY) |
