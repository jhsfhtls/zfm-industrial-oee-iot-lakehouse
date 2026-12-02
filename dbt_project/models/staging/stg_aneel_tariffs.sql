SELECT
    CAST(tariff_id AS VARCHAR) AS tariff_id,
    CAST(tariff_period AS VARCHAR) AS tariff_period,
    CAST(tariff_flag AS VARCHAR) AS tariff_flag,
    CAST(timezone AS VARCHAR) AS timezone,
    CAST(brl_per_kwh AS DECIMAL(18, 4)) AS brl_per_kwh,
    CAST(effective_from AS DATE) AS effective_from
FROM read_csv_auto('{{ var("reference_dir") }}/aneel_tou_tariffs.csv', header = true)
