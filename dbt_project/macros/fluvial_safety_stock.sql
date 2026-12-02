{% macro drought_lead_time_days(level_col) -%}
    CASE
        WHEN {{ level_col }} < 14.0 THEN 46
        WHEN {{ level_col }} < 16.0 THEN 38
        ELSE 16
    END
{%- endmacro %}

{% macro drought_lead_time_sigma(level_col) -%}
    CASE
        WHEN {{ level_col }} < 14.0 THEN 7.0
        WHEN {{ level_col }} < 16.0 THEN 5.0
        ELSE 2.0
    END
{%- endmacro %}

{% macro fluvial_ss_dynamic(z_col, lt_col, sigma_d_col, d_avg_col, sigma_lt_col) -%}
    CAST(
        CEIL(
            {{ z_col }} * SQRT(
                (CAST({{ lt_col }} AS DOUBLE) * POWER({{ sigma_d_col }}, 2))
                + (POWER(CAST({{ d_avg_col }} AS DOUBLE), 2) * POWER({{ sigma_lt_col }}, 2))
            )
        ) AS BIGINT
    )
{%- endmacro %}
