{{
    config(
        materialized='incremental',
        unique_key='source_record_id',
        incremental_strategy='delete+insert',
    )
}}
-- One player in one match. unique_key is the player season page, so a newer
-- page replaces all of its rows.
--
-- Which team did the player represent? Team pages list only the current
-- roster, so a player who moved mid-season is resolved with the dated career
-- stint covering the match day; otherwise with the only match team the player
-- is linked to (stints + rosters). Unresolved rows keep team_id NULL and fail
-- the not_null test.
--
-- Run `dbt build --full-refresh` after changing this logic: incremental runs
-- only process pages loaded since the last run.
with stats as (
    select *
    from {{ ref('brz_pls__player_match_stats') }}
    where _is_latest {{ loaded_since_last_run() }}
),

matches as (
    select
        source_name, match_id, home_team_id, away_team_id,
        {{ local_date('start_time') }} as match_date
    from {{ ref('brz_pls__matches') }}
    where _is_latest
),

stints as ({{ pls_career_stints() }}),

rosters as (
    select source_name, tour_id, player_id, team_id
    from {{ ref('brz_pls__team_rosters') }}
    where _is_latest
),

resolved as (
    select
        st.*,
        (
            select list(distinct s.team_source_id)
            from stints as s
            where s.source_name = st.source_name
              and s.tour_id = st.tour_id
              and s.player_id = st.player_id
              and s.team_source_id in (m.home_team_id, m.away_team_id)
              and (s.date_from is null or s.date_from <= m.match_date)
              and (s.date_to is null or m.match_date <= s.date_to)
        ) as covering_teams,
        list_distinct(list_concat(
            coalesce((
                select list(s.team_source_id)
                from stints as s
                where s.source_name = st.source_name
                  and s.tour_id = st.tour_id
                  and s.player_id = st.player_id
                  and s.team_source_id in (m.home_team_id, m.away_team_id)
            ), []),
            coalesce((
                select list(r.team_id)
                from rosters as r
                where r.source_name = st.source_name
                  and r.tour_id = st.tour_id
                  and r.player_id = st.player_id
                  and r.team_id in (m.home_team_id, m.away_team_id)
            ), [])
        )) as linked_teams
    from stats as st
    left join matches as m using (source_name, match_id)
),

team_chosen as (
    select
        *,
        case
            when len(covering_teams) = 1 then covering_teams[1]
            when len(linked_teams) = 1 then linked_teams[1]
        end as team_source_id
    from resolved
)

select
    {{ canonical_id('match', 'match_id', 'source_name') }} as match_id,
    {{ canonical_id('player', 'player_id', 'source_name') }} as player_id,
    case
        when team_source_id is not null
            then {{ canonical_id('team', 'team_source_id', 'source_name') }}
    end as team_id,
    sets_played,
    points_total,
    serve_total as serve_attempts,
    serve_errors,
    serve_aces as service_aces,
    reception_total as reception_attempts,
    reception_errors,
    -- PLS publishes reception quality as a rounded %; recover the counts
    -- (exact for up to 100 receptions).
    case
        when reception_total = 0 then 0
        when reception_positive_pct is not null
            then cast(round(reception_total * reception_positive_pct / 100) as integer)
    end as positive_receptions,
    case
        when reception_total = 0 then 0
        when reception_perfect_pct is not null
            then cast(round(reception_total * reception_perfect_pct / 100) as integer)
    end as perfect_receptions,
    attack_total as attack_attempts,
    attack_errors,
    attack_blocked,
    attack_kills,
    block_points,
    source_name,
    -- a page ID is only unique within its league site
    source_name || ':' || _source_record_id as source_record_id,
    _loaded_at,
    {{ identity_version() }} as _identity_version
from team_chosen
