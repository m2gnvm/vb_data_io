{#
  Canonical IDs (ADR-006), identical to vbdata.identity.mint_id in Python:
      <prefix>_ + first 12 hex chars of sha256("<source>:<entity>:<source_id>")
  An identity override wins over the minted ID: manual merges (id_overrides
  seed) and automatic player matches across leagues (silver_identity_overrides).
#}
{% macro canonical_id(entity, source_id, source="'plusliga'") -%}
    {#- The overrides are read through private column names (_o_*): in a
        correlated subquery an unqualified caller column such as source_name
        would otherwise bind to the overrides table's own column. -#}
    coalesce(
        (
            select o._o_canonical_id
            from (
                select
                    entity_type as _o_entity_type,
                    source_name as _o_source_name,
                    source_id as _o_source_id,
                    canonical_id as _o_canonical_id
                from {{ ref('silver_identity_overrides') }}
            ) as o
            where o._o_entity_type = '{{ entity }}'
              and o._o_source_name = {{ source }}
              and o._o_source_id = cast({{ source_id }} as varchar)
        ),
        {{ mint_id(entity, source_id, source) }}
    )
{%- endmacro %}

{# The minted ID alone, without overrides (used to build the overrides). #}
{% macro mint_id(entity, source_id, source) -%}
    {%- set prefixes = {'team': 'tm', 'player': 'pl', 'match': 'mt', 'venue': 'vn'} -%}
    '{{ prefixes[entity] }}_'
    || left(sha256({{ source }} || ':{{ entity }}:' || cast({{ source_id }} as varchar)), 12)
{%- endmacro %}

{# Key for matching people across sources: lower case, no diacritics, letters
   and digits only. strip_accents leaves Polish ł/Ł alone, so map them first ("Paweł" and
   CEV's "Pawel" must match). #}
{% macro person_key(text) -%}
    trim(regexp_replace(
        lower(strip_accents(replace(replace({{ text }}, 'ł', 'l'), 'Ł', 'L'))),
        '[^a-z0-9]+', '-', 'g'
    ), '-')
{%- endmacro %}

{# URL-style slug, used as the source ID of venues (PLS has no venue IDs). #}
{% macro slug(text) -%}
    trim(regexp_replace(lower(strip_accents({{ text }})), '[^a-z0-9]+', '-', 'g'), '-')
{%- endmacro %}

{# Fingerprint of every identity override (manual merges + automatic player
   matches). Incremental models store it per row as _identity_version. #}
{% macro identity_version() -%}
    (
        select md5(coalesce(string_agg(
            entity_type || '|' || source_name || '|' || source_id || '|' || canonical_id, ','
            order by entity_type, source_name, source_id
        ), ''))
        from {{ ref('silver_identity_overrides') }}
    )
{%- endmacro %}

{# Incremental filter: only Bronze rows loaded after the last run of this
   model, unless the identity overrides changed since then (a team merge was
   added, a player was matched across leagues): then every row is reprocessed,
   because rows built earlier carry canonical IDs from the old overrides. #}
{% macro loaded_since_last_run(column='_loaded_at') -%}
    {%- if is_incremental() -%}
        and (
            {{ column }} > (
                select coalesce(max(_loaded_at), timestamptz '1900-01-01') from {{ this }}
            )
            or (select max(_identity_version) from {{ this }}) is distinct from {{ identity_version() }}
        )
    {%- endif -%}
{%- endmacro %}
