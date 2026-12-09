-- Regular-season table per season, PlusLiga rules: table points, then wins,
-- then set ratio, then small-points ratio.
with totals as (
    select
        season_id,
        team_id,
        count(*) as matches_played,
        count(*) filter (where is_win) as wins,
        count(*) filter (where not is_win) as losses,
        sum(league_points) as league_points,
        sum(sets_won) as sets_won,
        sum(sets_lost) as sets_lost,
        sum(points_won) as points_won,
        sum(points_lost) as points_lost
    from {{ ref('int_team_matches') }}
    where phase = 'regular_season'
    group by season_id, team_id
)

select
    row_number() over (
        partition by t.season_id
        order by
            t.league_points desc,
            t.wins desc,
            {{ safe_divide('t.sets_won', 't.sets_lost') }} desc nulls first,
            {{ safe_divide('t.points_won', 't.points_lost') }} desc nulls first
    ) as position,
    t.season_id,
    t.team_id,
    bts.team_name,
    t.matches_played,
    t.wins,
    t.losses,
    t.league_points,
    t.sets_won,
    t.sets_lost,
    round({{ safe_divide('t.sets_won', 't.sets_lost') }}, 3) as set_ratio,
    t.points_won,
    t.points_lost,
    round({{ safe_divide('t.points_won', 't.points_lost') }}, 3) as point_ratio
from totals t
left join {{ ref('bridge_team_season') }} bts using (season_id, team_id)
