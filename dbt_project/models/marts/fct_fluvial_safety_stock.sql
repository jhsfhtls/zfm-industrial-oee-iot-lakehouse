WITH manaus_min_level AS (
    SELECT
        CAST(MIN(level_meters) AS DOUBLE) AS min_manaus_level_meters
    FROM {{ ref('stg_ana_river_levels') }}
    WHERE port_hub = 'Manaus'
),
calc AS (
    SELECT
        m.bom_sku,
        m.material_name,
        m.warehouse_stock_units,
        m.in_transit_units,
        m.daily_avg_consumption_units,
        r.min_manaus_level_meters,
        CAST({{ drought_lead_time_days('r.min_manaus_level_meters') }} AS BIGINT) AS drought_adjusted_lead_time_days,
        {{ fluvial_ss_dynamic(
            'm.service_level_z',
            drought_lead_time_days('r.min_manaus_level_meters'),
            'm.daily_consumption_stddev',
            'm.daily_avg_consumption_units',
            drought_lead_time_sigma('r.min_manaus_level_meters')
        ) }} AS ss_dynamic_units
    FROM {{ ref('dim_material_bom') }} m
    CROSS JOIN manaus_min_level r
),
with_rop AS (
    SELECT
        *,
        CAST(CEIL((daily_avg_consumption_units * drought_adjusted_lead_time_days) + ss_dynamic_units) AS BIGINT) AS rop_units,
        CAST(ROUND(CAST(warehouse_stock_units AS DOUBLE) / CAST(daily_avg_consumption_units AS DOUBLE), 2) AS DOUBLE) AS days_of_cover
    FROM calc
)
SELECT
    CAST(bom_sku AS VARCHAR) AS bom_sku,
    CAST(material_name AS VARCHAR) AS material_name,
    warehouse_stock_units,
    in_transit_units,
    daily_avg_consumption_units,
    min_manaus_level_meters,
    drought_adjusted_lead_time_days,
    ss_dynamic_units,
    rop_units,
    days_of_cover,
    CAST(
        CASE
            WHEN warehouse_stock_units < ss_dynamic_units THEN 'CRITICAL_STARVATION_RISK'
            WHEN warehouse_stock_units < rop_units THEN 'LINE_STARVATION_RISK'
            ELSE 'SAFE'
        END AS VARCHAR
    ) AS fluvial_risk_status
FROM with_rop
