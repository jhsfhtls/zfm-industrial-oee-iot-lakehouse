# zfm-industrial-oee-iot-lakehouse

Motor Open-Core de Convergência Industrial OT/IT, Telemetria IoT **Sparkplug B v3.0 / OPC-UA**, OEE **ISO 22400**, Logística Fluvial Amazônica e Compliance Fiscal **Suframa PIN / PPB** para o Polo Industrial de Manaus (PIM / ZFM).

## Arquitetura (SPEC v1.0)

- **Isolamento Purdue / ISA-95:** Fronteira DMZ unidirecional (*outbound-only*, zero conexões de entrada ou escrita em CLPs) e simulador determinístico (`seed=42`) Sparkplug B v3.0 (`NBIRTH`, `DBIRTH`, `NDATA`, `DDATA`, `NDEATH`, `DDEATH`).
- **Resiliência de Borda (*Store-and-Forward*):** Buffer local `SQLite WAL` com deduplicação idempotente, watermark para eventos fora de ordem e máquina de estados `NDEATH` -> `COMM_LOSS_UNACCOUNTED`.
- **Rigor ISO 22400 & FinOps Energético:** Invariante algébrico `OEE == A * P_raw * Q == (Good_Count * Ideal_Cycle_Time) / PBT`, flag `DQ_SPEED_ANOMALY` e apuração energética/tributária em `DECIMAL(18,4)` (`ROUND_HALF_EVEN`, zero `float`).
- **Tríade ZFM:** Estoque de segurança fluvial dinâmico (`ANA/SNIRH`), auditoria regressiva de 120 dias de internamento Suframa PIN + etapas do PPB e conector dual `../public-data-gateway` / fixtures offline (`$0/mês`).
- **Medallion `dbt-duckdb` & 4 Interfaces:** Contratos `ODCS v3.1`, paridade entre CLI `zio`, SDK `ZfmIndustrialOee`, `FastAPI /api/v1/*` (`127.0.0.1:8090`, `read_only=True`) e servidor opcional `zio-mcp`, além de ponte SRE (`--dry-run` padrão).

> [!IMPORTANT]
> **Repositório 100% Stateless & Open-Core:** Este repositório público utiliza exclusivamente dados sintéticos (`seed=42`). Dados fabris reais, chaves reais de NF-e/PIN e PII são estritamente proibidos na árvore do projeto.

## Quickstart Reprodutível

```powershell
# Windows (PowerShell)
./scripts/bootstrap.ps1
```

```bash
# Linux / macOS
bash scripts/bootstrap.sh
```

## Uso nas 4 Interfaces (`SDK == CLI == FastAPI == MCP`)

```bash
# 1. Simular telemetria, gravar Bronze ZSTD e construir marts dbt-duckdb
zio ingest --seed 42 --frames 120 --json

# 2. Consultar Gold marts via DuckDB read_only=True
zio oee --json
zio downtime --json
zio fluvial-risk --json
zio pin-compliance --json

# 3. Avaliar alertas SRE (sempre --dry-run por padrão)
zio sre-alerts --json

# 4. Subir API local (127.0.0.1:8090) ou servidor stdio MCP opcional
zio serve --host 127.0.0.1 --port 8090
zio-mcp
```

## Documentação

- [Arquitetura e Matriz Red-Team](docs/ARCHITECTURE.md)
- [ADRs](docs/adr/)
- [Contratos ODCS v3.1](contracts/odcs/)
