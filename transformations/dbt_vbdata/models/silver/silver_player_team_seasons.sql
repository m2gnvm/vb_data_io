-- A player's membership of a team in a competition season. Team pages list
-- only the current roster, so dated career stints are the main source; roster
-- entries without a stint are added without dates.
with stints as (
    select
        source_name,
        tour_id,
        player_id,
        team_source_id as team_id,
        min(date_from) as date_from,
        max(date_to) as date_to,
        arg_max(shirt_number, date_from) as shirt_number,
        arg_max(position_label, date_from) as position_label
    from ({{ pls_career_stints() }})
    group by source_name, tour_id, player_id, team_source_id
),

rosters as (
    select source_name, tour_id, player_id, team_id, shirt_number, position_label
    from {{ ref('brz_pls__team_rosters') }}
    where _is_latest
),

combined as (
    select
        s.source_name, s.tour_id, s.player_id, s.team_id,
        coalesce(s.shirt_number, r.shirt_number) as shirt_number,
        coalesce(s.position_label, r.position_label) as position_label,
        s.date_from, s.date_to
    from stints as s
    left join rosters as r using (source_name, tour_id, player_id, team_id)
    union all
    select
        r.source_name, r.tour_id, r.player_id, r.team_id, r.shirt_number, r.position_label,
        null, null
    from rosters as r
    anti join stints as s using (source_name, tour_id, player_id, team_id)
)

select
    {{ season_id('se.competition_id', 'se.start_year') }} as season_id,
    {{ canonical_id('player', 'c.player_id', 'c.source_name') }} as player_id,
    {{ canonical_id('team', 'c.team_id', 'c.source_name') }} as team_id,
    case when c.shirt_number between 0 and 99 then c.shirt_number end as shirt_number,
    pm.position,
    c.date_from,
    c.date_to
from combined as c
join {{ ref('pls_tours') }} as se using (source_name, tour_id)
left join {{ ref('position_map') }} as pm
    on pm.source_name = c.source_name and pm.source_label = lower(trim(c.position_label))
