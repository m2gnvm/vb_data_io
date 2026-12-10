-- Regular-season table after every round ("Termin"), for table-race charts.
-- Derived from immutable match results, so history needs no snapshots: the
-- table after round N is a cumulative sum over rounds 1..N. A match counts in
-- its scheduled round even when it was played later (postponed).
with team_matches as (
    select t.*, m.round
    from {{ ref('int_team_matches') }} as t
    join {{ ref('fct_match') }} as m using (match_id)
    where t.phase = 'regular_season' and m.round is not null
),

grid as (
    -- every team in every round of its season, also rounds it did not play
    select r.season_id, r.round, t.team_id
    from (select distinct season_id, round from team_matches) as r
    join (select distinct season_id, team_id from team_matches) as t using (season_id)
),

cumulative as (
    select
        g.season_id,
        g.round,
        g.team_id,
        count(tm.match_id) as matches_played,
        count(tm.match_id) filter (where tm.is_win) as wins,
        coalesce(sum(tm.league_points), 0) as league_points,
        coalesce(sum(tm.sets_won), 0) as sets_won,
        coalesce(sum(tm.sets_lost), 0) as sets_lost,
        coalesce(sum(tm.points_won), 0) as points_won,
        coalesce(sum(tm.points_lost), 0) as points_lost
    from grid as g
    left join team_matches as tm
        on tm.season_id = g.season_id and tm.team_id = g.team_id and tm.round <= g.round
    group by g.season_id, g.round, g.team_id
)

select
    c.season_id,
    c.round,
    row_number() over (
        partition by c.season_id, c.round
        order by
            c.league_points desc,
            c.wins desc,
            {{ safe_divide('c.sets_won', 'c.sets_lost') }} desc nulls first,
            {{ safe_divide('c.points_won', 'c.points_lost') }} desc nulls first,
            c.team_id
    ) as position,
    c.team_id,
    bts.team_name,
    c.matches_played,
    c.wins,
    c.matches_played - c.wins as losses,
    c.league_points,
    c.sets_won,
    c.sets_lost
from cumulative as c
left join {{ ref('bridge_team_season') }} as bts using (season_id, team_id)
