-- SCD Type 2 view of players from the dbt snapshot (transaction time:
-- when the platform observed each version, not when it was true in reality).
select
    dbt_scd_id as player_sk,
    player_id,
    full_name,
    birth_date,
    position,
    height_cm,
    dbt_valid_from as valid_from,
    coalesce(dbt_valid_to, timestamptz '9999-12-31') as valid_to,
    dbt_valid_to is null as is_current
from {{ ref('snap_players') }}
