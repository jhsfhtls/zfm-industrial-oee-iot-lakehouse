SELECT
    CAST(workcenter_id AS VARCHAR) AS workcenter_id,
    CAST(workcenter_family AS VARCHAR) AS workcenter_family,
    CAST(edge_node_id AS VARCHAR) AS edge_node_id,
    CAST(device_id AS VARCHAR) AS device_id,
    CAST(bom_sku AS VARCHAR) AS bom_sku,
    CAST(ideal_cycle_time_sec AS DOUBLE) AS ideal_cycle_time_sec,
    CAST(required_ppb_stage AS VARCHAR) AS required_ppb_stage,
    CAST(max_scrap_tolerance_ratio AS DECIMAL(18, 4)) AS max_scrap_tolerance_ratio,
    CAST(daily_avg_consumption_units AS BIGINT) AS daily_avg_consumption_units
FROM read_csv_auto('{{ var("reference_dir") }}/bom_ppb_catalog.csv', header = true)
