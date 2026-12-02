{{
    config(
        materialized='incremental',
        incremental_strategy='delete+insert',
        unique_key='interval_pk'
    )
}}

WITH valid_events AS (
    SELECT *
    FROM {{ ref('int_sparkplug_seq_unwrapped') }}
    WHERE NOT is_orphan_ndeath
),
with_neighbors AS (
    SELECT
        *,
        LEAD(event_ts_utc) OVER (
            PARTITION BY edge_node_id, device_id
            ORDER BY event_ts_utc, outbox_seq
        ) AS next_event_ts_utc,
        LAG(kwh_total) OVER (
            PARTITION BY edge_node_id, device_id
            ORDER BY event_ts_utc, outbox_seq
        ) AS prev_kwh_total,
        LAG(machine_state) OVER (
            PARTITION BY edge_node_id, device_id
            ORDER BY event_ts_utc, outbox_seq
        ) AS prev_machine_state
    FROM valid_events
),
durations AS (
    SELECT
        *,
        COALESCE(CAST(EPOCH(next_event_ts_utc) - EPOCH(event_ts_utc) AS BIGINT), 60) AS duration_sec,
        CAST(
            CASE
                WHEN prev_kwh_total IS NULL THEN 0
                WHEN kwh_total >= prev_kwh_total THEN kwh_total - prev_kwh_total
                ELSE kwh_total
            END AS DECIMAL(18, 4)
        ) AS kwh_delta
    FROM with_neighbors
),
tariffs AS (
    SELECT tariff_period, brl_per_kwh
    FROM {{ ref('stg_aneel_tariffs') }}
    WHERE tariff_flag = '{{ var("tariff_flag", "VERDE") }}'
)
SELECT
    d.event_pk AS interval_pk,
    d.edge_node_id,
    d.device_id,
    d.msg_type,
    d.bd_seq,
    d.seq_monotonic,
    d.event_ts_utc,
    d.shift_date,
    d.shift_id,
    d.duration_sec,
    CASE
        WHEN d.msg_type IN ('NDEATH', 'DDEATH') OR d.duration_sec > {{ var('ttl_seconds', 180) }}
            THEN 'COMM_LOSS_UNACCOUNTED'
        ELSE d.machine_state
    END AS effective_state,
    (
        d.machine_state = 'UNPLANNED_DOWN'
        AND COALESCE(d.prev_machine_state, '') != 'UNPLANNED_DOWN'
        AND d.msg_type NOT IN ('NDEATH', 'DDEATH')
        AND d.duration_sec <= {{ var('ttl_seconds', 180) }}
    ) AS is_failure_onset,
    d.good_count_delta,
    d.scrap_count_delta,
    d.rework_count_delta,
    d.ideal_cycle_time_sec,
    d.kwh_delta,
    t.brl_per_kwh,
    CAST(ROUND(d.kwh_delta * t.brl_per_kwh, 4) AS DECIMAL(18, 4)) AS energy_cost_brl,
    d.work_order_id,
    d.ppb_stage
FROM durations d
JOIN tariffs t ON d.tariff_period = t.tariff_period
