# backend/financials/periods.py
"""The quarter model: cumulative -> discrete, TTM windows, comparable periods, annual views.

Vietnamese filings are cumulative within a fiscal year (Q2 means H1, Q3 means 9M, Q4 means the year). The provider
mostly stores the cumulative figure, so every flow metric has to be differenced before it can be compared, summed or
turned into a margin. Balance-sheet items are point-in-time and must never be differenced.

Rules implemented here (each one is visible in the output, nothing is applied silently):

* `detect_cumulative` decides per statement file, from the data: a flow series is cumulative when, in most years,
  Q2 >= Q1, Q3 >= Q2 and Q4 >= Q3 while Q1 sits near a quarter of Q4. Sparse series abstain (returns False) rather
  than guess.
* `discrete` differences within the fiscal year and yields None where the previous quarter is missing — an unknown
  increment is not zero, and it is not "the total so far".
* `ttm` needs four consecutive discrete quarters; otherwise None.
* `same_quarter_last_year` is the only growth comparison used for interim periods (Q2 vs Q2), because comparing H1 to
  a full year is a category error. Annual growth uses Q4 (the full-year cumulative).
* `annual` sums the four discrete quarters of a year for flows, and takes the last quarter for stocks.
"""
from __future__ import annotations

from dataclasses import dataclass


def qkey(y: int, q: int) -> tuple[int, int]:
    return (int(y), int(q))


def add_quarters(y: int, q: int, delta: int) -> tuple[int, int]:
    n = (y * 4 + (q - 1)) + delta
    return divmod(n, 4)[0], divmod(n, 4)[1] + 1


@dataclass(frozen=True)
class Quarter:
    y: int
    q: int
    end: str
    pub: str | None = None

    @property
    def key(self) -> tuple[int, int]:
        return (self.y, self.q)

    @property
    def label(self) -> str:
        return f"{self.y}Q{self.q}"


class Grid:
    """The period axis of one statement file, with quarter arithmetic."""

    def __init__(self, periods: list[dict]):
        self.periods = [Quarter(int(p["y"]), int(p["q"]), p.get("end") or "", p.get("pub")) for p in periods]
        self.index = {p.key: i for i, p in enumerate(self.periods)}

    def __len__(self) -> int:
        return len(self.periods)

    def __iter__(self):
        return iter(self.periods)

    def get(self, y: int, q: int) -> Quarter | None:
        i = self.index.get(qkey(y, q))
        return self.periods[i] if i is not None else None

    def at(self, y: int, q: int) -> int | None:
        return self.index.get(qkey(y, q))

    def prev(self, i: int) -> int | None:
        p = self.periods[i]
        return self.at(*add_quarters(p.y, p.q, -1))

    def year_ago(self, i: int) -> int | None:
        p = self.periods[i]
        return self.at(p.y - 1, p.q)

    def published(self, i: int) -> str | None:
        return self.periods[i].pub


def _year_quarters(grid: Grid, values: list[float | None]) -> dict[int, dict[int, float]]:
    by_year: dict[int, dict[int, float]] = {}
    for i, p in enumerate(grid.periods):
        v = values[i] if i < len(values) else None
        if v is not None:
            by_year.setdefault(p.y, {})[p.q] = v
    return by_year


def cumulative_signature(grid: Grid, values: list[float | None]) -> float | None:
    """Fraction of complete years whose Q1..Q4 path looks cumulative (Q2~2xQ1, Q3~3xQ1, Q4~4xQ1).

    Monotonic growth is *not* evidence of cumulation — a growing company's quarterly revenue also rises every quarter
    (FPT: 1.0x, 1.2x, 1.25x, 1.43x of Q1). The giveaway is the multiple of Q1: ~4x for a cumulative year, ~1.4x for
    discrete quarters. Returns None when no year is usable, so sparse series abstain instead of guessing.
    """
    checked = matched = 0
    for y, qs in _year_quarters(grid, values).items():
        if any(q not in qs for q in (1, 2, 3, 4)):
            continue
        q1 = qs[1]
        if q1 is None or abs(q1) < 1e-9:
            continue
        if any(qs[q] * q1 <= 0 for q in (2, 3, 4)):      # sign flip: ratio meaningless
            continue
        r2, r3, r4 = (qs[q] / q1 for q in (2, 3, 4))
        checked += 1
        if 1.55 <= r2 <= 2.45 and 2.45 <= r3 <= 3.55 and 3.05 <= r4 <= 5.0:
            matched += 1
    if not checked:
        return None
    return matched / checked


def detect_cumulative(grid: Grid, flow_series: dict[str, list[float | None]]) -> bool:
    """True when the file's flow series are cumulative within the fiscal year (most series, most years)."""
    votes = []
    for values in flow_series.values():
        sig = cumulative_signature(grid, values)
        if sig is not None:
            votes.append(sig)
    if not votes:
        return False
    return sum(1 for v in votes if v >= 0.5) / len(votes) >= 0.6


def discrete(grid: Grid, values: list[float | None], cumulative: bool) -> list[float | None]:
    """Cumulative within-year values -> single-quarter values (same list length and alignment)."""
    out: list[float | None] = [None] * len(grid)
    if not cumulative:
        for i in range(min(len(values), len(grid))):
            out[i] = values[i]
        return out
    for i, p in enumerate(grid.periods):
        v = values[i] if i < len(values) else None
        if v is None:
            continue
        if p.q == 1:
            out[i] = v
            continue
        j = grid.prev(i)
        if j is None or (values[j] if j < len(values) else None) is None:
            out[i] = None                      # missing predecessor: the increment is unknown, not zero
            continue
        out[i] = v - values[j]
    return out


def ttm(grid: Grid, values: list[float | None], kind: str = "flow") -> list[float | None]:
    """Trailing-twelve-month sum of four consecutive discrete quarters (None when the window is not complete)."""
    out: list[float | None] = [None] * len(grid)
    if kind != "flow":
        return out
    for i, p in enumerate(grid.periods):
        idxs = [i]
        cur = i
        for _ in range(3):
            cur = grid.prev(cur)
            if cur is None:
                break
            idxs.append(cur)
        if len(idxs) < 4:
            continue
        window = [values[k] if k < len(values) else None for k in idxs]
        if any(w is None for w in window):
            continue
        out[i] = sum(window)                       # type: ignore[arg-type]
    return out


def average_of(grid: Grid, values: list[float | None], i: int, lag: int = 4) -> float | None:
    """Average of the balance now and `lag` quarters ago — the standard ROE/ROA denominator."""
    now = values[i] if i < len(values) else None
    j = grid.at(*add_quarters(grid.periods[i].y, grid.periods[i].q, -lag)) if lag else i
    then = values[j] if j is not None and j < len(values) else None
    if now is None or then is None:
        return now                                 # one balance is better than none: caller records ESTIMATED
    return (now + then) / 2


def yoy(grid: Grid, values: list[float | None], i: int) -> tuple[float | None, float | None]:
    """(current, same quarter last year) for interim periods; for Q4 both are full-year values."""
    cur = values[i] if i < len(values) else None
    j = grid.year_ago(i)
    prev = values[j] if j is not None and j < len(values) else None
    return cur, prev


def annual(grid: Grid, values: list[float | None], kind: str = "flow") -> dict[int, float | None]:
    """Fiscal-year view: summed discrete quarters for flows, the Q4 balance for stocks (None if incomplete)."""
    out: dict[int, float | None] = {}
    years = sorted({p.y for p in grid.periods})
    for y in years:
        qs = {q: grid.at(y, q) for q in (1, 2, 3, 4)}
        idx = [i for i in qs.values() if i is not None]
        if kind != "flow":
            last = qs.get(4) if qs.get(4) is not None else (idx[-1] if idx else None)
            out[y] = values[last] if last is not None and last < len(values) else None
            continue
        if len(idx) < 4:
            out[y] = None
            continue
        window = [values[i] if i < len(values) else None for i in (qs[1], qs[2], qs[3], qs[4])]
        out[y] = None if any(w is None for w in window) else sum(window)   # type: ignore[arg-type]
    return out


def is_annual_period(grid: Grid, i: int) -> bool:
    """Q4 of the stored series is the full year, even though the provider labels it as a quarter."""
    return grid.periods[i].q == 4
