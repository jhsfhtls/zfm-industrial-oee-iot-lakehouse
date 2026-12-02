WITH agg AS (
    SELECT
        i.shift_date,
        i.shift_id,
        w.workcenter_id,
        i.edge_node_id,
        i.device_id,
        CAST(COALESCE(SUM(CASE WHEN i.effective_state = 'PLANNED_DOWN' THEN i.duration_sec ELSE 0 END), 0) AS BIGINT) AS planned_down_sec,
        CAST(COALESCE(SUM(CASE WHEN i.effective_state = 'RUNNING' THEN i.duration_sec ELSE 0 END), 0) AS BIGINT) AS operating_sec,
        CAST(COALESCE(SUM(CASE WHEN i.effective_state IN ('UNPLANNED_DOWN', 'IDLE') THEN i.duration_sec ELSE 0 END), 0) AS BIGINT) AS unplanned_down_sec,
        CAST(COALESCE(SUM(CASE WHEN i.effective_state = 'COMM_LOSS_UNACCOUNTED' THEN i.duration_sec ELSE 0 END), 0) AS BIGINT) AS comm_loss_unaccounted_sec,
        CAST(COALESCE(SUM(i.good_count_delta), 0) AS BIGINT) AS good_count,
        CAST(COALESCE(SUM(i.scrap_count_delta), 0) AS BIGINT) AS scrap_count,
        CAST(COALESCE(SUM(i.rework_count_delta), 0) AS BIGINT) AS rework_count,
        CAST(MAX(w.ideal_cycle_time_sec) AS DOUBLE) AS ideal_cycle_time_sec,
        CAST(COALESCE(SUM(i.kwh_delta), 0) AS DECIMAL(18, 4)) AS kwh_consumed,
        CAST(COALESCE(SUM(i.energy_cost_brl), 0) AS DECIMAL(18, 4)) AS energy_cost_brl
    FROM {{ ref('int_machine_state_intervals') }} i
    JOIN {{ ref('dim_workcenter') }} w
      ON i.edge_node_id = w.edge_node_id AND i.device_id = w.device_id
    GROUP BY 1, 2, 3, 4, 5
),
derived AS (
    SELECT
        *,
        CAST(operating_sec + unplanned_down_sec + comm_loss_unaccounted_sec AS BIGINT) AS planned_busy_sec,
        CAST(planned_down_sec + operating_sec + unplanned_down_sec + comm_loss_unaccounted_sec AS BIGINT) AS total_shift_sec,
        CAST(good_count + scrap_count + rework_count AS BIGINT) AS produced_count
    FROM agg
),
kpis AS (
    SELECT
        *,
        CAST({{ iso22400_availability('operating_sec', 'planned_busy_sec') }} AS DOUBLE) AS availability,
        CAST({{ iso22400_performance_raw('ideal_cycle_time_sec', 'produced_count', 'operating_sec') }} AS DOUBLE) AS performance_raw,
        CAST({{ iso22400_quality('good_count', 'produced_count') }} AS DOUBLE) AS quality
    FROM derived
)
SELECT
    CAST(shift_date AS DATE) AS shift_date,
    CAST(shift_id AS VARCHAR) AS shift_id,
    CAST(workcenter_id AS VARCHAR) AS workcenter_id,
    CAST(edge_node_id AS VARCHAR) AS edge_node_id,
    CAST(device_id AS VARCHAR) AS device_id,
    total_shift_sec,
    planned_down_sec,
    planned_busy_sec,
    operating_sec,
    unplanned_down_sec,
    comm_loss_unaccounted_sec,
    good_count,
    scrap_count,
    rework_count,
    produced_count,
    ideal_cycle_time_sec,
    availability,
    performance_raw,
    CAST(CASE WHEN performance_raw IS NOT NULL THEN LEAST(performance_raw, 1.0) ELSE NULL END AS DOUBLE) AS performance_capped_100,
    CAST(COALESCE(performance_raw > 1.0, FALSE) AS BOOLEAN) AS dq_speed_anomaly,
    quality,
    CAST(availability * performance_raw * quality AS DOUBLE) AS oee_raw,
    CAST(
        CASE WHEN total_shift_sec > 0
             THEN (availability * performance_raw * quality) * (CAST(planned_busy_sec AS DOUBLE) / CAST(total_shift_sec AS DOUBLE))
             ELSE NULL END AS DOUBLE
    ) AS teep,
    kwh_consumed,
    energy_cost_brl,
    CAST(
        CASE WHEN good_count > 0
             THEN CAST(ROUND(energy_cost_brl / CAST(good_count AS DECIMAL(18, 4)), 4) AS DECIMAL(18, 4))
             ELSE NULL END AS DECIMAL(18, 4)
    ) AS energy_cost_per_good_unit_brl
FROM kpis
