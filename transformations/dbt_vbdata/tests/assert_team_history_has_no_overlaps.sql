-- SCD2 rule: versions of the same team must not overlap in time.
select a.team_id, a.version, b.version as overlapping_version
from {{ ref('dim_team_history') }} as a
join {{ ref('dim_team_history') }} as b
    on a.team_id = b.team_id
    and a.version < b.version
    and a.valid_to >= b.valid_from
