{% macro iso22400_availability(operating_sec_col, planned_busy_sec_col) -%}
    CASE WHEN {{ planned_busy_sec_col }} > 0
         THEN CAST({{ operating_sec_col }} AS DOUBLE) / CAST({{ planned_busy_sec_col }} AS DOUBLE)
         ELSE NULL END
{%- endmacro %}

{% macro iso22400_performance_raw(ideal_cycle_sec_col, produced_count_col, operating_sec_col) -%}
    CASE WHEN {{ operating_sec_col }} > 0
         THEN (CAST({{ ideal_cycle_sec_col }} AS DOUBLE) * CAST({{ produced_count_col }} AS DOUBLE)) / CAST({{ operating_sec_col }} AS DOUBLE)
         ELSE NULL END
{%- endmacro %}

{% macro iso22400_quality(good_count_col, produced_count_col) -%}
    CASE WHEN {{ produced_count_col }} > 0
         THEN CAST({{ good_count_col }} AS DOUBLE) / CAST({{ produced_count_col }} AS DOUBLE)
         ELSE NULL END
{%- endmacro %}
