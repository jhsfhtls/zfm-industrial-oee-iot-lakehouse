# zfm-industrial-oee-iot-lakehouse

> **OT/IT Industrial Telemetry & Compliance Lakehouse:** Purdue/ISA-95 DMZ isolation, **Sparkplug B v3.0 / OPC-UA** telemetry ingestion, **ISO 22400** OEE computation, Amazon fluvial logistics tracking, and **Suframa PIN / PPB** fiscal compliance for the Manaus Industrial Pole (`Python`, `DuckDB`, `dbt`, `Parquet`, `FastAPI`, `MCP`).

> **Stateless & Synthetic Data Guarantee:** This public repository runs exclusively on deterministic synthetic data (`seed=42`). Real plant telemetry, real NF-e/PIN keys, and PII are strictly prohibited.

---

## 1. Architecture & Data Flow

```mermaid
flowchart LR
    SIM["Sparkplug B v3.0 / OPC-UA Telemetry Simulator (seed=42)"] --> DMZ["Outbound-Only Purdue DMZ + SQLite WAL Store-and-Forward"]
    DMZ --> BRZ["Bronze Parquet (ZSTD) + ODCS v3.1 Contracts"]
    BRZ --> DBT["dbt-duckdb Gold Marts (ISO 22400 OEE, Fluvial Stock, Suframa PIN/PPB)"]
    DBT --> IFACE["SDK ZfmIndustrialOee | CLI zio | FastAPI /api/v1/* | MCP zio-mcp"]
    DBT --> SRE["SRE Alert Bridge (--dry-run Default)"]
```

### Core Engineering Pillars

- **Purdue / ISA-95 Isolation:** Unidirectional outbound-only DMZ boundary (zero inbound connections or writes to PLCs) paired with a deterministic Sparkplug B v3.0 simulator (`NBIRTH`, `DBIRTH`, `NDATA`, `DDATA`, `NDEATH`, `DDEATH`).
- **Edge Store-and-Forward Resilience:** Local `SQLite WAL` buffer with idempotent deduplication, watermark handling for out-of-order events, and an explicit `NDEATH` -> `COMM_LOSS_UNACCOUNTED` state machine.
- **ISO 22400 OEE & Financial Rigor:** Enforces the algebraic OEE invariant `OEE == A * P_raw * Q == (Good_Count * Ideal_Cycle_Time) / PBT`, `DQ_SPEED_ANOMALY` flagging, and `DECIMAL(18,4)` (`ROUND_HALF_EVEN`, zero `float`) precision for energy and fiscal calculations.
- **ZFM Domain Compliance:** Dynamic Amazon fluvial safety-stock modeling using public hydrology feeds or offline fixtures, alongside 120-day Suframa PIN internment deadlines and PPB compliance tracking.
- **Medallion `dbt-duckdb` & Multi-Interface Parity:** Enforced `ODCS v3.1` contracts and unified behavior across CLI (`zio`), Python SDK (`ZfmIndustrialOee`), loopback FastAPI (`127.0.0.1:8090`, `read_only=True`), optional stdio MCP (`zio-mcp`), and dry-run-by-default SRE alerts.

---

## 2. Quickstart & Usage

```powershell
# Windows (PowerShell)
./scripts/bootstrap.ps1
```

```bash
# Linux / macOS
bash scripts/bootstrap.sh
```

```bash
# 1. Simulate telemetry, write Bronze ZSTD Parquet, and build dbt-duckdb Gold marts
zio ingest --seed 42 --frames 120 --json

# 2. Query Gold marts via DuckDB (read_only=True)
zio oee --json
zio downtime --json
zio fluvial-risk --json
zio pin-compliance --json

# 3. Evaluate SRE alerts (--dry-run by default)
zio sre-alerts --json

# 4. Run local loopback FastAPI (127.0.0.1:8090) or stdio MCP server
zio serve --host 127.0.0.1 --port 8090
zio-mcp
```

---

## 3. Repository Map

| Path | Purpose |
| :--- | :--- |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) & [`docs/adr/`](docs/adr/) | System architecture, Red-Team matrix, and Architecture Decision Records |
| [`contracts/odcs/`](contracts/odcs/) | Declarative `ODCS v3.1` data contracts |
| [`dbt_project/`](dbt_project/) | `dbt-duckdb` staging and Gold dimensional/OEE/compliance models |
| [`src/`](src/) | Core Python package (`zio` CLI, `ZfmIndustrialOee` SDK, simulator, FastAPI, `zio-mcp`) |
| [`scripts/`](scripts/) & [`tests/`](tests/) | Environment bootstrap scripts and offline verification `pytest` suite |
