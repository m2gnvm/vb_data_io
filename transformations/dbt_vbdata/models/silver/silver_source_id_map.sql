-- Crosswalk: every source identifier -> canonical identifier (ADR-006).
-- IDs are minted deterministically; the id_overrides seed holds manual merges.
with seen as (
    select 'team' as entity_type, cast(team_id as varchar) as source_id, team_name as label
    from {{ ref('brz_plusliga__team_seasons') }} where _is_latest
    union all
    select 'team', cast(home_team_id as varchar), home_team_name
    from {{ ref('brz_plusliga__matches') }} where _is_latest
    union all
    select 'team', cast(away_team_id as varchar), away_team_name
    from {{ ref('brz_plusliga__matches') }} where _is_latest
    union all
    select 'player', cast(player_id as varchar), full_name
    from {{ ref('brz_plusliga__players') }} where _is_latest
    union all
    select 'player', cast(player_id as varchar), player_name
    from {{ ref('brz_plusliga__team_rosters') }} where _is_latest
    union all
    select 'match', cast(match_id as varchar), null
    from {{ ref('brz_plusliga__schedule') }} where _is_latest
    union all
    select 'venue', {{ slug('venue_name') }}, venue_name
    from {{ ref('brz_plusliga__matches') }} where _is_latest and venue_name is not null
),

distinct_ids as (
    select entity_type, source_id, min(label) as source_label
    from seen
    group by entity_type, source_id
)

{% for entity in ['team', 'player', 'match', 'venue'] %}
select
    entity_type,
    'plusliga' as source_name,
    source_id,
    {{ canonical_id(entity, 'source_id') }} as canonical_id,
    source_label
from distinct_ids
where entity_type = '{{ entity }}'
{% if not loop.last %}union all{% endif %}
{% endfor %}
