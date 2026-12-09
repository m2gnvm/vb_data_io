-- One row per canonical player, with the most recent team and position.
with latest_roster as (
    select
        r.player_id,
        arg_max(r.team_id, s.start_year * 10000 + coalesce(dayofyear(r.date_from), 0)) as latest_team_id,
        arg_max(r.position, s.start_year) as latest_position
    from {{ ref('silver_player_team_seasons') }} r
    join {{ ref('silver_seasons') }} s using (season_id)
    group by r.player_id
)

select
    p.player_id,
    p.full_name,
    p.birth_date,
    p.nationality,
    coalesce(lr.latest_position, p.position) as position,
    p.height_cm,
    lr.latest_team_id
from {{ ref('silver_players') }} p
left join latest_roster lr using (player_id)
