-- A team in a competition season, with that season's (sponsor) name.
select
    {{ season_id('s.competition_id', 's.start_year') }} as season_id,
    {{ canonical_id('team', 't.team_id', 't.source_name') }} as team_id,
    t.team_name,
    t.source_name,
    t._source_record_id as source_record_id
from {{ ref('brz_pls__team_seasons') }} as t
join {{ ref('pls_tours') }} as s using (source_name, tour_id)
where t._is_latest
