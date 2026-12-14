# Published fundamental analysis — VN100

One compact record per VN100 constituent, written by `backend/analyze_fundamentals.py`
(see `docs/FUNDAMENTALS_ENGINE.md` §13). These files are served to the frontend directly
(`frontend/lib/data.ts` → `financials/vn100/<SYM>.json`).

| file | contents |
|---|---|
| `index.json` | the 100 symbols, the 100 metric labels, status vocabulary, peer-universe note |
| `<SYM>.json` | one company: periods, metrics with status/confidence/latest value, provenance, score, validation, signals, annual history, valuation |
| `summary.json` | headline numbers of the universe run that produced these records |

Read it like this:

* `metrics[id].status` is one of `REPORTED`, `MAPPED`, `DERIVED`, `ESTIMATED`, `PARTIALLY_AVAILABLE`, `CONFLICTED`,
  `INVALID`. `missing[id]` holds the reason a metric could not be established; `not_applicable` lists the ids that do
  not apply to the company's statement template.
* **A missing value is not zero.** `missing_is_zero` is `false` in `index.json`, and no consumer should coerce blanks.
* `score.score` is `null` when coverage is below `score.coverage_floor`; `score.status` then reads
  `INSUFFICIENT_DATA` and the dimensions still show what was evaluable.
* Every number keeps its `method` and, for mapped source lines, the provider `report`/`norm_id` it came from.

Regenerate with the command in `docs/FUNDAMENTALS_ENGINE.md` §13. Membership is today's VN100, so the set is
survivorship-biased by construction.
