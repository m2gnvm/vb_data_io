{#
  Canonical IDs (ADR-006), identical to vbdata.identity.mint_id in Python:
      <prefix>_ + first 12 hex chars of sha256("<source>:<entity>:<source_id>")
  A row in the id_overrides seed wins over the minted ID (manual merges).
#}
{% macro canonical_id(entity, source_id, source="'plusliga'") -%}
    {%- set prefixes = {'team': 'tm', 'player': 'pl', 'match': 'mt', 'venue': 'vn'} -%}
    coalesce(
        (
            select o.canonical_id
            from {{ ref('id_overrides') }} as o
            where o.entity_type = '{{ entity }}'
              and o.source_name = {{ source }}
              and o.source_id = cast({{ source_id }} as varchar)
        ),
        '{{ prefixes[entity] }}_'
        || left(sha256({{ source }} || ':{{ entity }}:' || cast({{ source_id }} as varchar)), 12)
    )
{%- endmacro %}

{# URL-style slug, used as the source ID of venues (PLS has no venue IDs). #}
{% macro slug(text) -%}
    trim(regexp_replace(lower(strip_accents({{ text }})), '[^a-z0-9]+', '-', 'g'), '-')
{%- endmacro %}

{% macro plusliga_season_id(start_year) -%}
    'plusliga-' || cast({{ start_year }} as varchar)
{%- endmacro %}

{# Incremental filter: only Bronze rows loaded after the last run of this model. #}
{% macro loaded_since_last_run(column='_loaded_at') -%}
    {%- if is_incremental() -%}
        and {{ column }} > (select coalesce(max(_loaded_at), timestamptz '1900-01-01') from {{ this }})
    {%- endif -%}
{%- endmacro %}

{# Career stints that point at a PlusLiga team in the same season as the page.
   Links to other leagues (e.g. tauron1liga.pl) have their own tour IDs. #}
{% macro plusliga_career_stints() -%}
    select tour_id, player_id, team_source_id, date_from, date_to, shirt_number, position_label
    from {{ ref('brz_plusliga__player_careers') }}
    where _is_latest
      and team_url_host in ('www.tauronliga.pl', 'tauronliga.pl')
      and team_tour_id = tour_id
      and team_source_id is not null
{%- endmacro %}
