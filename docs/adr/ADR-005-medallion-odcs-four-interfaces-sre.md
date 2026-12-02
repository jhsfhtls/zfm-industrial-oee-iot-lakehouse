# ADR-005: Medallion dbt-duckdb, Contratos ODCS v3.1, 4 Interfaces & Ponte SRE

- **Status:** Aceito
- **Data:** 2026-12-02
- **Referências:** `POP_T_154`, `POP_T_181`, `POP_T_182`

## Contexto
Os satélites Open-Core do ecossistema C.O.R.E. exigem governança contratual estrita, paridade comportamental entre interfaces locais e automação SRE segura sem risco de disparos externos acidentais ou exposição de dados reais.

## Decisão
1. **Medallion `dbt-duckdb` & Contratos `ODCS v3.1` (`POP_T_181`):** Bronze `Parquet ZSTD` append-only (com quarentena `data/quarantine/` para desvios `ODCS v3.1`) -> Silver incremental (`delete+insert`) -> Gold Star Schema com `contract: {enforced: true}`, `100%` de cobertura documental e auditoria AST `sqlglot`.
2. **Paridade nas 4 Interfaces:** Toda operação delega para a fachada `ZfmIndustrialOee`, servindo CLI `zio` (`Typer`), SDK Python, REST API `FastAPI /api/v1/*` (bind `127.0.0.1:8090`, DuckDB `read_only=True` em leituras e `PrivacyBoundaryError` contra dados reais no repo público) e servidor opcional `zio-mcp` (`stdio` JSON-RPC 2.0 com `<untrusted_data>`).
3. **Ponte SRE (`POP_T_182`):** Exportador idempotente (`SEV-1..SEV-4`) compatível com `../ops-sla-telemetry-lakehouse`, operando sempre em `--dry-run` por padrão (`--execute --confirm` obrigatório para escrita externa).

## Consequências
- **Positivas:** Acoplamento limpo com os satélites irmãos e zero custo de infraestrutura externa.
- **Trade-offs:** Exige manutenção de testes de paridade entre as 4 interfaces a cada novo endpoint ou comando.
