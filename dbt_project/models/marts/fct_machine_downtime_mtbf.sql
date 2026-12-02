WITH agg AS (
    SELECT
        i.shift_date,
        w.workcenter_id,
        i.edge_node_id,
        i.device_id,
        CAST(COALESCE(SUM(CASE WHEN i.is_failure_onset THEN 1 ELSE 0 END), 0) AS BIGINT) AS failure_count,
        CAST(COALESCE(SUM(CASE WHEN i.effective_state = 'RUNNING' THEN i.duration_sec ELSE 0 END), 0) AS BIGINT) AS total_operating_sec,
        CAST(COALESCE(SUM(CASE WHEN i.effective_state = 'UNPLANNED_DOWN' THEN i.duration_sec ELSE 0 END), 0) AS BIGINT) AS total_repair_sec,
        CAST(COALESCE(SUM(CASE WHEN i.effective_state = 'COMM_LOSS_UNACCOUNTED' THEN i.duration_sec ELSE 0 END), 0) AS BIGINT) AS comm_loss_sec
    FROM {{ ref('int_machine_state_intervals') }} i
    JOIN {{ ref('dim_workcenter') }} w
      ON i.edge_node_id = w.edge_node_id AND i.device_id = w.device_id
    GROUP BY 1, 2, 3, 4
)
SELECT
    CAST(shift_date AS DATE) AS shift_date,
    CAST(workcenter_id AS VARCHAR) AS workcenter_id,
    CAST(edge_node_id AS VARCHAR) AS edge_node_id,
    CAST(device_id AS VARCHAR) AS device_id,
    failure_count,
    total_operating_sec,
    total_repair_sec,
    comm_loss_sec,
    CAST(CASE WHEN failure_count > 0 THEN CAST(total_operating_sec AS DOUBLE) / CAST(failure_count AS DOUBLE) ELSE NULL END AS DOUBLE) AS mtbf_sec,
    CAST(CASE WHEN failure_count > 0 THEN CAST(total_repair_sec AS DOUBLE) / CAST(failure_count AS DOUBLE) ELSE NULL END AS DOUBLE) AS mttr_sec
FROM agg
