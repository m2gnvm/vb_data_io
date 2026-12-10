-- All versions of tauronligakobiet_player_match_stats, exactly as loaded. _is_latest marks the rows
-- of the newest snapshot of each page; Silver models use only those.
select
    *,
    {{ is_latest_snapshot() }} as _is_latest
from {{ source('bronze_lake', 'tauronligakobiet_player_match_stats') }}
