{{
    config(
        materialized='incremental',
        unique_key='match_id',
        incremental_strategy='delete+insert',
    )
}}
-- One row per set. unique_key is the match, so a newer match page replaces
-- all of that match's sets at once.
select
    {{ canonical_id('match', 'match_id', 'source_name') }} as match_id,
    set_number,
    home_points,
    away_points,
    duration_minutes,
    is_golden_set,
    _loaded_at,
    {{ identity_version() }} as _identity_version
from {{ ref('brz_pls__match_sets') }}
where _is_latest {{ loaded_since_last_run() }}
