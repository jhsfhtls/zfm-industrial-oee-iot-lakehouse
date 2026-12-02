WITH inv AS (
    SELECT
        CAST(bom_sku AS VARCHAR) AS bom_sku,
        CAST(material_name AS VARCHAR) AS material_name,
        CAST(warehouse_stock_units AS BIGINT) AS warehouse_stock_units,
        CAST(in_transit_units AS BIGINT) AS in_transit_units,
        CAST(daily_avg_consumption_units AS BIGINT) AS daily_avg_consumption_units,
        CAST(daily_consumption_stddev AS DOUBLE) AS daily_consumption_stddev,
        CAST(service_level_z AS DOUBLE) AS service_level_z
    FROM read_csv_auto('{{ var("reference_dir") }}/material_inventory_seed42.csv', header = true)
),
wc_agg AS (
    SELECT
        bom_sku,
        CAST(COUNT(DISTINCT required_ppb_stage) AS BIGINT) AS required_ppb_stages_count,
        CAST(MAX(max_scrap_tolerance_ratio) AS DECIMAL(18, 4)) AS max_scrap_tolerance_ratio
    FROM {{ ref('dim_workcenter') }}
    GROUP BY 1
)
SELECT
    i.bom_sku,
    i.material_name,
    i.warehouse_stock_units,
    i.in_transit_units,
    i.daily_avg_consumption_units,
    i.daily_consumption_stddev,
    i.service_level_z,
    CAST(COALESCE(w.required_ppb_stages_count, 0) AS BIGINT) AS required_ppb_stages_count,
    CAST(COALESCE(w.max_scrap_tolerance_ratio, 0.0150) AS DECIMAL(18, 4)) AS max_scrap_tolerance_ratio
FROM inv i
LEFT JOIN wc_agg w ON i.bom_sku = w.bom_sku
