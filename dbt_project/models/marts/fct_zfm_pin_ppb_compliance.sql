WITH observed_stages AS (
    SELECT DISTINCT
        w.bom_sku,
        i.ppb_stage
    FROM {{ ref('int_machine_state_intervals') }} i
    JOIN {{ ref('dim_workcenter') }} w
      ON i.edge_node_id = w.edge_node_id AND i.device_id = w.device_id
    WHERE i.effective_state = 'RUNNING'
),
required_vs_observed AS (
    SELECT
        w.bom_sku,
        CAST(COUNT(DISTINCT w.required_ppb_stage) AS BIGINT) AS required_stages_count,
        CAST(COUNT(DISTINCT o.ppb_stage) AS BIGINT) AS observed_stages_count,
        CAST(MAX(w.max_scrap_tolerance_ratio) AS DECIMAL(18, 4)) AS max_scrap_tolerance_ratio
    FROM {{ ref('dim_workcenter') }} w
    LEFT JOIN observed_stages o
      ON w.bom_sku = o.bom_sku AND w.required_ppb_stage = o.ppb_stage
    GROUP BY 1
),
ledger_enriched AS (
    SELECT
        l.nfe_access_key,
        l.supplier_cnpj,
        l.bom_sku,
        l.nfe_issue_date,
        l.pin_status,
        CAST(DATE_DIFF('day', l.nfe_issue_date, CAST('{{ var("as_of_date", "2026-12-01") }}' AS DATE)) AS BIGINT) AS days_elapsed,
        CAST(120 - DATE_DIFF('day', l.nfe_issue_date, CAST('{{ var("as_of_date", "2026-12-01") }}' AS DATE)) AS BIGINT) AS days_remaining_120d,
        l.icms_exempt_brl,
        l.ipi_exempt_brl,
        l.pis_cofins_exempt_brl,
        l.consumed_bom_qty,
        l.scrap_qty,
        CAST(ROUND(CAST(l.scrap_qty AS DECIMAL(18, 4)) / CAST(l.consumed_bom_qty AS DECIMAL(18, 4)), 4) AS DECIMAL(18, 4)) AS scrap_ratio,
        CAST(COALESCE(r.max_scrap_tolerance_ratio, 0.0150) AS DECIMAL(18, 4)) AS max_scrap_tolerance_ratio,
        CAST(COALESCE(r.required_stages_count, 0) > 0 AND COALESCE(r.observed_stages_count, 0) = COALESCE(r.required_stages_count, 0) AS BOOLEAN) AS ppb_stage_verified
    FROM {{ ref('stg_zfm_pin_ledger') }} l
    LEFT JOIN required_vs_observed r ON l.bom_sku = r.bom_sku
)
SELECT
    CAST(nfe_access_key AS VARCHAR) AS nfe_access_key,
    CAST(supplier_cnpj AS VARCHAR) AS supplier_cnpj,
    CAST(bom_sku AS VARCHAR) AS bom_sku,
    nfe_issue_date,
    CAST(pin_status AS VARCHAR) AS pin_status,
    days_elapsed,
    days_remaining_120d,
    CAST(
        CASE
            WHEN pin_status = 'PIN_INTERNADO' THEN 'INTERNADO_OK'
            WHEN days_remaining_120d < 0 THEN 'EXPIRED_GLOSA_RISK'
            WHEN days_remaining_120d < 15 THEN 'CRITICAL_LT_15D'
            WHEN days_remaining_120d < 30 THEN 'WARN_LT_30D'
            ELSE 'IN_WINDOW_OK'
        END AS VARCHAR
    ) AS pin_risk_status,
    ppb_stage_verified,
    CAST(scrap_ratio <= max_scrap_tolerance_ratio AS BOOLEAN) AS scrap_tolerance_ok,
    CAST(
        CASE
            WHEN pin_status = 'PIN_INTERNADO' THEN 0.0000
            ELSE ROUND((icms_exempt_brl + ipi_exempt_brl + pis_cofins_exempt_brl) * CAST(1.3000 AS DECIMAL(18, 4)), 4)
        END AS DECIMAL(18, 4)
    ) AS tax_clawback_exposure_brl
FROM ledger_enriched
