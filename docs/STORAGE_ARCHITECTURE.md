# Data Storage & Repository Size Optimization

## 1. Storage Audit
- **Total workspace size:** ~557 MB
- **Largest datasets (`data/valuation/`):**
  - `VNXALL.json` (3.5 MB), `MARKET.json` (3.5 MB), `HOSE.json` (3.5 MB), `VNALL.json` (3.4 MB), `VN100.json` (3.0 MB), `VNX50.json` (2.7 MB), `VNSML.json` (2.7 MB), `VNMID.json` (2.4 MB), `VN30.json` (2.2 MB), `VNSI.json` (1.8 MB).
- **Frequently updated datasets:** Daily OHLCV (`data/prices/`), technical indicators (`data/indicators/`), daily valuation snapshots (`data/valuation/`), and quarterly financial statements (`data/fundamentals/`).
- **1 / 3 / 5-Year Growth Estimate:** At ~250 trading days/year across ~400+ stocks and 24+ indices, raw JSON + Git delta objects grow by ~150–250 MB/year (~0.5 GB in 3 years, ~1.0+ GB in 5 years) if committed directly to Git.

## 2. Data Classification
- **GitHub Storage:** Source code, configuration, documentation, unit-test fixtures, small static market snapshots (`overview.json`, `status.json`, `stocks.json`).
- **External Object Storage (Cloudflare R2):** Long-term historical OHLCV (`data/prices/`), technical indicators (`data/indicators/`), historical financial statements (`data/fundamentals/`), and valuation snapshots (`data/valuation/`).
- **Database (Optional / Future):** User portfolios, saved watchlists, custom valuation assumptions.

## 3. Storage Architecture (Cloudflare R2 vs. Supabase)
- **Selected:** **Cloudflare R2** (S3-compatible object storage) with public CDN URL.
- **Rationale:** Zero egress fees, native JSON/gzip serving, seamless Vercel compatibility via `NEXT_PUBLIC_DATA_BASE_URL`, and zero server/ORM overhead for read-only static JSON datasets.

## 4. Centralized Data-Access Layer
- Implemented in `frontend/lib/data.ts`:
  - In-memory request deduplication & caching (`_cache`).
  - Exponential-backoff retry (`fetchWithRetry`).
  - Graceful fallback to `FALLBACK_BASE` (GitHub raw) if `NEXT_PUBLIC_DATA_BASE_URL` is unreachable.
  - Typed domain helpers: `fetchIndexHistory`, `fetchStockHistory`, `fetchIndicators`, `fetchFundamentals`, `fetchValuation`.

## 5. Environment Variables
- `NEXT_PUBLIC_DATA_BASE_URL`: Public CDN/R2 base URL for `data/` (falls back to GitHub raw if unset).
- `R2_BUCKET`, `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`: Used by GitHub Actions to sync `data/` to R2.

## 6. Safe Migration Procedure
1. Back up `data/` to an offline archive.
2. Upload `data/` to Cloudflare R2 preserving relative paths (`indicators/`, `prices/`, `valuation/`, `fundamentals/`).
3. Verify file integrity (checksums / HTTP 200) and historical record counts.
4. Test frontend retrieval with `NEXT_PUBLIC_DATA_BASE_URL` pointing to R2.
5. Test backend sync workflow writing to R2.
6. Switch Vercel production `NEXT_PUBLIC_DATA_BASE_URL` to R2.
7. Retain GitHub `FALLBACK_BASE` as the automatic rollback path.
