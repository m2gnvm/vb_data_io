{#
  Bronze tables keep every version of every page. This flag marks the rows
  of the most recent snapshot of each page (source record).
#}
{% macro is_latest_snapshot() -%}
    dense_rank() over (
        partition by _source_record_id
        order by _retrieved_at desc, _snapshot_id desc
    ) = 1
{%- endmacro %}

{# Local (Polish) calendar date of a UTC timestamp. #}
{% macro local_date(ts) -%}
    cast(timezone('Europe/Warsaw', {{ ts }}) as date)
{%- endmacro %}
