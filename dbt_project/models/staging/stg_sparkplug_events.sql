WITH raw_bronze AS (
    SELECT *
    FROM read_parquet('{{ var("bronze_dir") }}/**/*.parquet', hive_partitioning = true)
)
SELECT
    MD5(
        edge_node_id || '|' || device_id || '|' || CAST(bd_seq AS VARCHAR) || '|'
        || CAST(msg_seq AS VARCHAR) || '|' || CAST(event_ts_utc AS VARCHAR) || '|' || payload_sha256
    ) AS event_pk,
    CAST(outbox_seq AS BIGINT) AS outbox_seq,
    CAST(batch_id AS VARCHAR) AS batch_id,
    CAST(topic AS VARCHAR) AS topic,
    CAST(edge_node_id AS VARCHAR) AS edge_node_id,
    CAST(device_id AS VARCHAR) AS device_id,
    CAST(msg_type AS VARCHAR) AS msg_type,
    CAST(bd_seq AS BIGINT) AS bd_seq,
    CAST(msg_seq AS INTEGER) AS msg_seq,
    CAST(event_ts_utc AS TIMESTAMPTZ) AS event_ts_utc,
    CAST(event_date_manaus AS DATE) AS shift_date,
    {{ manaus_local_hour('event_ts_utc') }} AS manaus_hour,
    CASE
        WHEN {{ manaus_local_hour('event_ts_utc') }} BETWEEN 6 AND 13 THEN 'T1'
        WHEN {{ manaus_local_hour('event_ts_utc') }} BETWEEN 14 AND 21 THEN 'T2'
        ELSE 'T3'
    END AS shift_id,
    {{ aneel_tariff_period('event_ts_utc') }} AS tariff_period,
    CAST(opcua_node_id AS VARCHAR) AS opcua_node_id,
    CAST(machine_state AS VARCHAR) AS machine_state,
    CAST(good_count_delta AS BIGINT) AS good_count_delta,
    CAST(scrap_count_delta AS BIGINT) AS scrap_count_delta,
    CAST(rework_count_delta AS BIGINT) AS rework_count_delta,
    CAST(ideal_cycle_time_sec AS DOUBLE) AS ideal_cycle_time_sec,
    CAST(temp_c AS DOUBLE) AS temp_c,
    CAST(vib_rms_mm_s AS DOUBLE) AS vib_rms_mm_s,
    CAST(kwh_total AS DECIMAL(18, 4)) AS kwh_total,
    CAST(downtime_reason_code AS VARCHAR) AS downtime_reason_code,
    CAST(work_order_id AS VARCHAR) AS work_order_id,
    CAST(ppb_stage AS VARCHAR) AS ppb_stage,
    CAST(payload_sha256 AS VARCHAR) AS payload_sha256
FROM raw_bronze
