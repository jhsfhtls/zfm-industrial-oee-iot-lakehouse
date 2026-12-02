SELECT
    shift_date,
    shift_id,
    workcenter_id,
    availability,
    performance_raw,
    quality,
    oee_raw
FROM {{ ref('fct_oee_shift_iso22400') }}
WHERE planned_busy_sec > 0
  AND operating_sec > 0
  AND produced_count > 0
  AND ABS(
      (availability * performance_raw * quality)
      - ((CAST(good_count AS DOUBLE) * ideal_cycle_time_sec) / CAST(planned_busy_sec AS DOUBLE))
  ) > 1e-6
