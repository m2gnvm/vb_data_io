# Metric definitions

Canonical VBdata.io definitions. Implemented in
`src/vbdata/models/canonical.py` now, and in the dbt metrics layer from M2.

Rules for every metric:
- Missing input → metric is `NULL`/`None`, never `0`.
- Zero denominator → `NULL`/`None`.
- When a provider uses a different formula, keep the provider's value in its
  own column (e.g. `pls_attack_eff_pct`) and document the difference here.

| Metric | Formula | Notes |
|---|---|---|
| Attack efficiency | `(attack_kills - attack_errors - attack_blocked) / attack_attempts` | Matches PLS "Atak Eff%". Blocked attacks count as errors. |
| Kill percentage | `attack_kills / attack_attempts` | PLS "Skut%". |
| Positive reception % | `positive_receptions / reception_attempts` | Positive includes perfect (PLS "Poz%" = (R+ + R#) / total). |
| Perfect reception % | `perfect_receptions / reception_attempts` | PLS "Perf%". |
| Serve efficiency | `(service_aces - serve_errors) / serve_attempts` | One simple definition; PLS "Eff%" may weight serve quality differently — verify in M1. |
