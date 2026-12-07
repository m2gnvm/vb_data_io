{# Canonical metric helpers. Definitions: docs/metrics/metrics.md.
   A zero or missing denominator gives NULL, never 0. #}

{% macro safe_divide(numerator, denominator) -%}
    ({{ numerator }})::double / nullif({{ denominator }}, 0)
{%- endmacro %}

{% macro attack_efficiency(kills, errors, blocked, attempts) -%}
    {{ safe_divide(kills ~ ' - ' ~ errors ~ ' - ' ~ blocked, attempts) }}
{%- endmacro %}

{% macro serve_efficiency(aces, errors, attempts) -%}
    {{ safe_divide(aces ~ ' - ' ~ errors, attempts) }}
{%- endmacro %}
