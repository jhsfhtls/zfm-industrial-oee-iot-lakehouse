{{
    config(
        materialized='incremental',
        incremental_strategy='delete+insert',
        unique_key='event_pk'
    )
}}

WITH ordered AS (
    SELECT
        *,
        LAG(msg_seq) OVER (
            PARTITION BY edge_node_id, device_id, bd_seq
            ORDER BY event_ts_utc, outbox_seq
        ) AS prev_msg_seq,
        MAX(bd_seq) OVER (
            PARTITION BY edge_node_id, device_id
            ORDER BY event_ts_utc, outbox_seq
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS active_bd_seq
    FROM {{ ref('stg_sparkplug_events') }}
),
wrap_flags AS (
    SELECT
        *,
        CASE WHEN prev_msg_seq IS NOT NULL AND msg_seq < prev_msg_seq THEN 1 ELSE 0 END AS did_wrap
    FROM ordered
)
SELECT
    event_pk,
    outbox_seq,
    batch_id,
    edge_node_id,
    device_id,
    msg_type,
    bd_seq,
    active_bd_seq,
    msg_seq,
    CAST(
        SUM(did_wrap) OVER (
            PARTITION BY edge_node_id, device_id, bd_seq
            ORDER BY event_ts_utc, outbox_seq
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) * 256 + msg_seq AS BIGINT
    ) AS seq_monotonic,
    (msg_type = 'NDEATH' AND bd_seq < active_bd_seq) AS is_orphan_ndeath,
    event_ts_utc,
    shift_date,
    shift_id,
    tariff_period,
    machine_state,
    good_count_delta,
    scrap_count_delta,
    rework_count_delta,
    ideal_cycle_time_sec,
    temp_c,
    vib_rms_mm_s,
    kwh_total,
    downtime_reason_code,
    work_order_id,
    ppb_stage
FROM wrap_flags
