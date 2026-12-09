-- Completed matches: the sets won counted from set rows must equal the score.
with won as (
    select
        match_id,
        count(*) filter (where home_points > away_points and not is_golden_set) as home_sets,
        count(*) filter (where away_points > home_points and not is_golden_set) as away_sets
    from {{ ref('silver_match_sets') }}
    group by match_id
)

select m.match_id, m.home_sets_won, w.home_sets, m.away_sets_won, w.away_sets
from {{ ref('fct_match') }} m
left join won w using (match_id)
where m.status = 'completed'
  and (w.match_id is null or m.home_sets_won != w.home_sets or m.away_sets_won != w.away_sets)
