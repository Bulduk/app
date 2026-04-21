# BetYes — Product Requirements Document (PRD)

## Problem Statement (verbatim from user, Turkish)
> Bana spor bahisleri için yes no sistemi planla sadece spor bahisleri olacsk polymsrket gibi ama spor ileri seviye uı ux olsun kullanıcı sayfa sayfa gezmesin oldupunca hızlı trade odsklı herşeyi planla veri çekme backend sql herşey tam çalılır sistem istiyorum opus 4.7 seciyorum seni

User follow-ups:
- Popüler sporlar, canlı veri (gerçek), kripto ile ödeme (Polygon, Solana, Base)
- Her kullanıcıya kayıt esnasında cüzdan adresi üretilsin; cüzdan bağlama (WalletConnect) de olsun
- Stripe da entegre olsun ama admin panelden aktiflik toggle
- API key'ler admin panelden eklenebilsin
- AI agent sistemi takip etsin (maç ekle, oran takibi)
- "Trade motoru canlı bahis anlık olacağı için" — main agent karar versin
- Agent için "OpenClaw" (free) — main agent belirtti: OpenClaw yerel/GPU gerektiriyor, uygun değil; bunun yerine Emergent Universal LLM Key + Claude Sonnet 4.5 kullanıldı (ücretsiz, Emergent paketinde dahil)

## Architecture
- **Backend**: FastAPI + Motor (MongoDB async) + JWT httpOnly cookies + bcrypt
- **Pricing**: LMSR (Logarithmic Market Scoring Rule), b=1000 liquidity parameter
- **Frontend**: React 19 + Tailwind + shadcn/ui + Recharts + Phosphor icons
- **Fonts**: Chivo (headings), IBM Plex Sans (body), JetBrains Mono (data)
- **Layout**: Single-page Bloomberg-terminal (markets list | chart+ticket | AI/Book/Positions/Tape tabs)
- **AI**: Claude Sonnet 4.5 via Emergent Universal LLM Key
- **Crypto**: EVM (eth-account) for Polygon+Base, Solana ed25519 (PyNaCl); Fernet-encrypted private keys
- **Sports Data**: The Odds API (admin-configurable key) with demo-seed fallback (12 popular markets)

## User Personas
1. **Retail sports trader** — wants fast, terminal-style trading on match outcomes with AI edge
2. **Admin operator** — adds sports API keys, toggles Stripe, creates manual markets, resolves markets

## Core Requirements (static)
- Yes/No prediction markets only, sports-focused
- Single-screen, no page-by-page navigation for main trading
- Real-time price/PnL updates (3s polling)
- Custodial crypto deposits on 3 chains + admin Stripe toggle
- AI analysis per market
- Admin role with panel

## What's Been Implemented (2026-02-21, Iteration 3)
### Phase 1 (MVP)
- Auth (JWT httpOnly cookies + bcrypt + admin seed), brute-force lockout with X-Forwarded-For
- LMSR pricing engine + custodial wallets (Polygon/Base EVM + Solana ed25519)
- Markets CRUD, Trading (quote/execute/close), Positions (live PnL), Leaderboard, Recent trades
- Claude Sonnet 4.5 AI insights (cached 10min)
- Admin panel (config, manual market create, resolve, stats, sync)
- The Odds API integration + demo seed (12 markets)
- Single-page Bloomberg terminal UI with 3 panels + live ticker

### Phase 2 (Iteration 3)
- **WebSocket /api/ws/ticks** — live market_update broadcast on every trade (frontend patches price instantly via `useTickSocket`)
- **Limit orders** — `POST /api/orders/limit` with budget escrow, auto-fire when price crosses trigger (3s worker loop), refund unused budget
- **Stop-loss** — `POST /api/orders/stop-loss` on a position; auto-closes when price drops below trigger
- **Orders tab** in right panel (list active, cancel, history) + Stop-Loss button on positions
- **Live Scoreboard strip** — marquee of live sports scores via Odds API /scores (30s cache)
- **Admin panel expansion** — 9 integration key fields (WalletConnect, Polygon/Base/Solana RPC, Stripe secret/publishable/webhook, Odds, Live-Scores) with masked display + save, Stripe toggle, AI toggle
- **Production hardening**
  - CORS regex (tighten-ready)
  - Dynamic `secure=True` cookies when x-forwarded-proto=https
  - Per-user rate limit: 30 req / 10s on /api/trade*, /api/orders/*
  - Scroll fix: body overflow-y:auto; terminal locks to viewport only on lg+

### Testing
- 37/37 pytest backend (iteration_3.json) — 100%
- Frontend verified: scroll, 5 right-panel tabs, Market/Limit switch, limit slider, stop-loss flow, admin keyfields all 9
- [x] Auth: register/login/logout/me/refresh + httpOnly cookies + admin seed + brute-force lockout (X-Forwarded-For aware, email-leading)
- [x] LMSR pricing engine (`pricing.py`) — cost, yes_price, no_price, trade_cost, shares_for_cost, market_snapshot, with overflow guards
- [x] Wallet generation (`wallets.py`) — EVM + Solana, Fernet-encrypted private keys, public view strips secrets
- [x] Markets CRUD (`markets.py`) — list/search/filter/sort/categories/chart/trades/orderbook
- [x] Trading — quote + execute + close_position with live price & balance updates
- [x] Positions — list with live PnL, close
- [x] Leaderboard + recent-trades feed
- [x] Admin panel API — config (keys, toggles), manual market create, resolve (pays winners), stats, sync-odds
- [x] The Odds API integration with fallback demo seed (12 markets: EPL, UCL, Süper Lig, NBA, NFL, NHL, MLB, Tennis, MMA)
- [x] AI insights (Claude Sonnet 4.5) cached 10min per market
- [x] Background sync loop (2min interval) for odds refresh + price history ticks
- [x] Indexes, CORS, startup seeding

### Frontend
- [x] Single-page Terminal layout (header + live ticker + 3-panel main)
- [x] Live Ticker marquee with top 25 markets
- [x] Markets List panel — search, sort, category pills, live YES/NO bars
- [x] Market View — header with live price flash, multi-timeframe chart (Recharts), Buy YES/NO ticket with quick budgets, live quote preview
- [x] Right Panel — AI tab (Claude 4.5), Order Book (synthetic from AMM curve), Positions (with close & PnL), Trade Tape
- [x] Auth Modal — login/register with cookie auth, error formatting
- [x] Wallet Sheet — multi-chain deposit addresses with QR + copy, Stripe-disabled notice
- [x] Admin route `/admin` — stats, integrations config (Odds API key input, Stripe toggle, AI toggle, Sync button), manual market create form, market list with Resolve YES/NO buttons
- [x] Sonner toasts, data-testids across all interactive elements

### Testing
- [x] 24/24 pytest backend tests passing (iteration_2.json)
- [x] Frontend end-to-end verified (register → trade → positions → AI)

## Credentials
- Admin: `admin@betyes.com` / `Admin123!`
- New users: any email; start with $1,000 demo balance

## Backlog (P1/P2 for next iteration)
- **P1** Dedicated WalletConnect flow (MetaMask/Phantom popup) + on-chain deposit confirmation listener
- **P1** Real Stripe flow (when admin toggles ON) — checkout session + webhook to credit balance
- **P1** WebSocket for sub-second price push (currently 3s polling)
- **P2** Leaderboard + social: weekly PnL rankings, share trade permalinks
- **P2** Limit orders + stop-loss on positions
- **P2** Mobile PWA: bottom tab nav (already partial via stacked panels)
- **P2** Rate limiting per user on /api/trade
- **P2** Production CORS tightening + secure=True cookies on HTTPS
- **P2** Live match scoreboard with real-time scores (requires sports live-events API)

## Business Enhancements (suggested)
- Creator-made custom markets (user-generated YES/NO with escrow) → platform fee
- Cash-out algorithm giving partial-win liquidity before event ends
- Sponsored "Featured Markets" row in the Markets List (revenue)
- Referral bonus: +$100 demo balance per invited user

## Data Model
- `users` — id, email, password_hash, username, role, balance, wallets{polygon,base,solana}, created_at
- `markets` — id, external_id, category, league, icon, question, home_team, away_team, starts_at, status, outcome, q_yes, q_no, liquidity, yes_price, no_price, volume, trades_count
- `positions` — id, user_id, market_id, side, shares, avg_price, updated_at
- `trades` — id, user_id, username, market_id, side, shares, cost, avg_price, timestamp
- `price_history` — market_id, yes_price, no_price, timestamp
- `config` — singleton with odds_api_key, stripe_enabled, stripe_api_key, ai_enabled
- `ai_insights` — market_id, text, generated_at, model
- `login_attempts` — identifier, count, last_at, locked_until

## Key API Endpoints
```
POST   /api/auth/register             public
POST   /api/auth/login                public
POST   /api/auth/logout               auth
GET    /api/auth/me                   auth
POST   /api/auth/refresh              cookie

GET    /api/markets                   public (query: category, status, search, sort, limit)
GET    /api/markets/categories        public
GET    /api/markets/{id}              public
GET    /api/markets/{id}/chart        public
GET    /api/markets/{id}/trades       public
GET    /api/markets/{id}/orderbook    public
GET    /api/markets/{id}/ai           auth

POST   /api/trade/quote               auth
POST   /api/trade                     auth
GET    /api/positions                 auth
POST   /api/positions/{id}/close      auth
GET    /api/trades/recent             public
GET    /api/leaderboard               public
GET    /api/wallet                    auth
GET    /api/public/config             public

GET    /api/admin/config              admin
POST   /api/admin/config              admin
POST   /api/admin/sync-odds           admin
POST   /api/admin/seed-demo           admin
POST   /api/admin/markets             admin
POST   /api/admin/markets/{id}/resolve admin
GET    /api/admin/stats               admin
```
