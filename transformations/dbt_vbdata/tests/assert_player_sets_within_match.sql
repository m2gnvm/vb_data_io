{{ config(severity='warn') }}
-- Warning, not an error: players credited with more sets than the match's set
-- table has. Seen in PlusLiga playoffs, where a golden set deciding a series
-- is counted on player pages but has no row on the match page (e.g. 2022/23
-- match 1102700: players credited with 6 sets, set table has 5). These
-- matches cannot be point-reconciled, so assert_player_points_reconcile
-- skips them; this test keeps them visible.
select
    m.match_id,
    m.season_id,
    m.source_match_id,
    m.sets_played as sets_in_set_table,
    max(p.sets_played) as max_player_sets
from {{ ref('fct_player_match_stats') }} as p
join {{ ref('fct_match') }} as m using (match_id)
group by m.match_id, m.season_id, m.source_match_id, m.sets_played
having max(p.sets_played) > m.sets_played
