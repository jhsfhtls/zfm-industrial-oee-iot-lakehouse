SELECT
    CAST(nfe_access_key AS VARCHAR) AS nfe_access_key,
    CAST(supplier_cnpj AS VARCHAR) AS supplier_cnpj,
    CAST(bom_sku AS VARCHAR) AS bom_sku,
    CAST(nfe_issue_date AS DATE) AS nfe_issue_date,
    CAST(pin_status AS VARCHAR) AS pin_status,
    CAST(icms_exempt_brl AS DECIMAL(18, 4)) AS icms_exempt_brl,
    CAST(ipi_exempt_brl AS DECIMAL(18, 4)) AS ipi_exempt_brl,
    CAST(pis_cofins_exempt_brl AS DECIMAL(18, 4)) AS pis_cofins_exempt_brl,
    CAST(consumed_bom_qty AS BIGINT) AS consumed_bom_qty,
    CAST(scrap_qty AS BIGINT) AS scrap_qty
FROM read_csv_auto(
    '{{ var("reference_dir") }}/suframa_pin_ledger_seed42.csv',
    header = true,
    types = {'nfe_access_key': 'VARCHAR', 'supplier_cnpj': 'VARCHAR'}
)
