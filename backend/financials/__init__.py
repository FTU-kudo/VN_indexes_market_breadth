# backend/financials/__init__.py
"""Intelligent financial-statement engine: map -> normalise -> validate -> derive -> score.

The package is deliberately split so the deterministic calculation engine never depends on the mapping layer's
internals, and neither depends on I/O:

  dictionary.py  what we care about: metrics, aliases (VI/EN/abbreviations), template ids, industry profiles
  mapping.py     line items -> metric evidence (id / alias / semantic), conflicts, rejections
  periods.py     quarter model: cumulative -> discrete, TTM, comparable periods, consolidated/separate
  derive.py      formulas: derived metrics with explicit inputs and refusal rules
  validate.py    accounting identity and plausibility checks -> INVALID / CONFLICTED
  industry.py    which metrics are applicable to which business model, and their weights
  scoring.py     coverage-aware fundamental score (never rewards missing data)
  pipeline.py    per-symbol analysis with full provenance
"""
