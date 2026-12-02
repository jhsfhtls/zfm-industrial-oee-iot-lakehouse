# Arquitetura Técnica — `zfm-industrial-oee-iot-lakehouse` (`SPEC v1.0`)

## 1. Visão Macro (Purdue OT/IT -> Medallion -> 4 Interfaces -> SRE)

```mermaid
flowchart TD
    OT["Purdue L0-L2: CLPs & Sensores (SMT, Solda, Injeção, QA, kWh)"] --> DMZ["Purdue L3.5 DMZ: Ponte Outbound-Only OPC-UA -> Sparkplug B v3.0"]
    DMZ --> WAL["Edge Store-and-Forward: SQLite WAL + Dedup bdSeq/seq + SHA-256"]
    WAL --> GATE{"Gate ODCS v3.1 + Fronteira POP_T_154"}
    GATE -- "Malformado" --> QUAR["Quarentena Isolada: data/quarantine/"]
    GATE -- "Válido" --> BRZ["Camada Bronze: Parquet ZSTD Append-Only"]
    PDG["Conector Dual POP_T_177: ../public-data-gateway ou Fixtures seed=42"] --> SLV
    BRZ --> SLV["Camada Silver dbt-duckdb: Watermark + FSM NDEATH -> COMM_LOSS_UNACCOUNTED"]
    SLV --> GLD["Camada Gold Kimball ODCS Enforced: OEE ISO 22400 + DECIMAL(18,4) + PIN/PPB + Fluvial"]
    GLD --> IFACE["4 Interfaces: CLI zio | SDK ZfmIndustrialOee | FastAPI 127.0.0.1 read_only | zio-mcp"]
    IFACE --> SRE["Ponte SRE POP_T_182: ../ops-sla-telemetry-lakehouse (--dry-run padrão)"]
```

## 2. Mapeamento OPC-UA -> Unified Namespace (Sparkplug B v3.0)

| Família Fabril | Nó OPC-UA Canônico (`ns=2;s=...`) | Tópico UNS Sparkplug B v3.0 | Métricas Principais | Etapa PPB Associada |
| :--- | :--- | :--- | :--- | :--- |
| `SMT_PICK_PLACE` | `PIM_MANAUS.L01.SMT_01.<Tag>` | `spBv1.0/PIM_MANAUS/<MSG>/edge_pim_01/smt_01` | `machine_state`, `good_count`, `scrap_count`, `rework_count`, `temp_c`, `vib_rms_mm_s`, `kwh_total` | `SMT_MOUNTED` |
| `WAVE_SOLDERING` | `PIM_MANAUS.L01.WAVE_01.<Tag>` | `spBv1.0/PIM_MANAUS/<MSG>/edge_pim_01/wave_01` | `machine_state`, `good_count`, `scrap_count`, `rework_count`, `temp_c`, `vib_rms_mm_s`, `kwh_total` | `WAVE_SOLDERED` |
| `INJECTION_MOLDING` | `PIM_MANAUS.L02.INJ_01.<Tag>` | `spBv1.0/PIM_MANAUS/<MSG>/edge_pim_02/inj_01` | `machine_state`, `good_count`, `scrap_count`, `rework_count`, `temp_c`, `vib_rms_mm_s`, `kwh_total` | `INJECTION_MOLDED` |
| `QA_TEST_BENCH` | `PIM_MANAUS.L01.QA_01.<Tag>` | `spBv1.0/PIM_MANAUS/<MSG>/edge_pim_01/qa_01` | `machine_state`, `good_count`, `scrap_count`, `rework_count`, `temp_c`, `vib_rms_mm_s`, `kwh_total` | `QA_TESTED` |

> `<MSG>` permitido exclusivamente em `{NBIRTH, DBIRTH, NDATA, DDATA, NDEATH, DDEATH}`.

## 3. Matriz Red-Team & Blindagens Obrigatórias

| Vetor de Risco | Referência | Controle Arquitetural | Gate de Verificação |
| :--- | :--- | :--- | :--- |
| Escrita/comando inbound em CLPs | `POP_T_118` | Enum `SparkplugMsgType` e contrato `ODCS v3.1` proíbem `NCMD`/`DCMD` | Testes unitários + estáticos |
| Inflação de OEE em blecautes | `POP_T_118` | `NDEATH`/`DDEATH`/timeout -> `COMM_LOSS_UNACCOUNTED`; `NDEATH` órfão descartado | FSM + testes de caos |
| Amputação de `Performance > 1.0` | `ISO 22400` | `dq_speed_anomaly = TRUE` preservando `performance_raw` e `performance_capped_100` | `hypothesis` + `dbt test` |
| Desvio IEEE 754 em BRL/impostos | `POP_B_180` | `DECIMAL(18,4)` (`ROUND_HALF_EVEN`), zero `float` financeiro/tributário | Testes de domínio + schema |
| Vazamento de dados reais/PII/secrets | `POP_T_154` | `PrivacyBoundaryError`, prefixo CNPJ `99xxxxxx`, zero `.env` | `test_phase00_contracts_and_hygiene.py` |
| Disparo externo não autorizado | `POP_T_182` | Bind `127.0.0.1:8090`, DuckDB `read_only=True`, SRE `--dry-run` padrão, `<untrusted_data>` no MCP | Testes de paridade 4x |
