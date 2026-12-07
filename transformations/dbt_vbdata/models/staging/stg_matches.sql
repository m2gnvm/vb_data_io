select
    match_id,
    competition_id,
    season_id,
    home_team_id,
    away_team_id,
    venue_id,
    match_date,
    start_time,
    status,
    phase as source_phase,
    case
        when lower(phase) like '%zasadnicza%' then 'regular_season'
        when lower(phase) like '%play%' then 'playoff'
        else 'other'
    end as phase,
    round,
    home_sets_won,
    away_sets_won,
    attendance,
    mvp_player_id,
    source_name,
    source_record_id as source_match_id
from {{ source('silver', 'matches') }}
