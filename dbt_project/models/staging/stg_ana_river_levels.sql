SELECT
    CAST(station_code AS VARCHAR) AS station_code,
    CAST(river_name AS VARCHAR) AS river_name,
    CAST(port_hub AS VARCHAR) AS port_hub,
    CAST(observation_date AS DATE) AS observation_date,
    CAST(level_meters AS DOUBLE) AS level_meters,
    CAST(regime AS VARCHAR) AS regime,
    CAST(lead_time_days AS BIGINT) AS lead_time_days,
    CAST(draft_restriction_flag AS BOOLEAN) AS draft_restriction_flag
FROM read_csv_auto(
    '{{ var("reference_dir") }}/ana_river_levels_seed42.csv',
    header = true,
    types = {'station_code': 'VARCHAR'}
)
