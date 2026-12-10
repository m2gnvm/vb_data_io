-- player_match_stats rows of every PLS league (PlusLiga, TAURON 1. Liga), with source_name.
-- Same schema per league; `union all by name` tolerates columns added later
-- in one league only (Iceberg schema evolution).
{{ union_pls_sources('player_match_stats') }}
