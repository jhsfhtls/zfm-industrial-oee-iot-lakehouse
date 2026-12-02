{% macro manaus_local_hour(ts_col) -%}
    CAST((((CAST(EPOCH({{ ts_col }}) AS BIGINT) - 14400) % 86400) + 86400) % 86400 / 3600 AS INTEGER)
{%- endmacro %}

{% macro aneel_tariff_period(ts_col) -%}
    CASE WHEN {{ manaus_local_hour(ts_col) }} >= 18 AND {{ manaus_local_hour(ts_col) }} < 21
         THEN 'PONTA'
         ELSE 'FORA_PONTA' END
{%- endmacro %}
