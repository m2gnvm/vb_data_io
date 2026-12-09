-- A team in a season, with that season's (sponsor) name.
select
    {{ plusliga_season_id('s.start_year') }} as season_id,
    {{ canonical_id('team', 't.team_id') }} as team_id,
    t.team_name,
    'plusliga' as source_name,
    t._source_record_id as source_record_id
from {{ ref('brz_plusliga__team_seasons') }} as t
join {{ ref('plusliga_seasons') }} as s using (tour_id)
where t._is_latest
