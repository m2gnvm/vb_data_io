{# PLS platform (PlusLiga, TAURON 1. Liga): helpers shared by Silver models. #}

{# Union of a Bronze view over all PLS leagues (var pls_sources), adding source_name. #}
{% macro union_pls_sources(table) -%}
    {%- for league in var('pls_sources') %}
select '{{ league }}' as source_name, *
from {{ ref('brz_' ~ league ~ '__' ~ table) }}
        {%- if not loop.last %}
union all by name
        {%- endif %}
    {%- endfor %}
{%- endmacro %}

{# Season ID: <competition>-<start year>, e.g. plusliga-2024, tauron1liga-2024. #}
{% macro season_id(competition_id, start_year) -%}
    {{ competition_id }} || '-' || cast({{ start_year }} as varchar)
{%- endmacro %}

{# Career stints that point at a team page of the *same* league site and the
   same season as the player page. Links to other leagues use their own team
   and tour IDs (e.g. a PlusLiga player's 1. Liga past). #}
{% macro pls_career_stints() -%}
    select
        c.source_name, c.tour_id, c.player_id, c.team_source_id, c.date_from, c.date_to,
        c.shirt_number, c.position_label
    from {{ ref('brz_pls__player_careers') }} as c
    join {{ ref('pls_sites') }} as site
        on site.source_name = c.source_name and site.host = c.team_url_host
    where c._is_latest
      and c.team_tour_id = c.tour_id
      and c.team_source_id is not null
{%- endmacro %}
