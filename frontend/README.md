# Frontend (Next.js)

Buyer pages (show list, seat map, order status, demo payment page) and the admin
dashboard. All data comes from the FastAPI backend; see the root README.

```bash
cp .env.example .env.local   # NEXT_PUBLIC_API_URL
npm install
npm run dev                  # http://localhost:3000
```

## Design

Dark "theatre" theme: black house, gold trim, green curtain, paper tickets. Mobile-first,
because most buyers arrive from Instagram on a phone. Screenshots: `docs/design/` (m- = phone, d- = desktop).

- Colours, fonts and every component style live in `app/globals.css` (tokens at the top).
- Theatre name, tagline, logo and contacts come from the backend (`/api/config`), so they are
  set in `backend/.env`: `THEATER_NAME`, `THEATER_TAGLINE`, `THEATER_LOGO_URL`,
  `CONTACT_WHATSAPP`, `CONTACT_INSTAGRAM`, `CONTACT_EMAIL`. The same values appear in the
  e-ticket email.
- Logo: put the file in `public/brand/` (see the README there). Without it, the site shows the
  first letter of the name in a gold circle.
- Poster: upload it in Admin > Konten > Kelola. Without one, a stand-in poster (curtain + gold title) is drawn.
- Prices, hold time and max seats are still read from the backend; nothing is hard-coded here.
