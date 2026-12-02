SELECT
    CAST(shift_id AS VARCHAR) AS shift_id,
    CAST(shift_name AS VARCHAR) AS shift_name,
    CAST(timezone AS VARCHAR) AS timezone,
    CAST(total_shift_sec AS BIGINT) AS total_shift_sec,
    CAST(planned_down_sec AS BIGINT) AS planned_down_sec,
    CAST(planned_busy_sec AS BIGINT) AS planned_busy_sec
FROM read_csv_auto('{{ var("reference_dir") }}/pim_shifts.csv', header = true)
