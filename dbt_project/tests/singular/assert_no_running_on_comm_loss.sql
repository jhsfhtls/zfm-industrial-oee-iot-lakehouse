SELECT
    interval_pk,
    edge_node_id,
    device_id,
    msg_type,
    duration_sec,
    effective_state
FROM {{ ref('int_machine_state_intervals') }}
WHERE (msg_type IN ('NDEATH', 'DDEATH') OR duration_sec > {{ var('ttl_seconds', 180) }})
  AND effective_state = 'RUNNING'
