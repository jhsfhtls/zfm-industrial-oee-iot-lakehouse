# ADR-002: Buffer Edge Store-and-Forward (SQLite WAL) & Máquina de Estados NDEATH

- **Status:** Aceito
- **Data:** 2026-12-02
- **Referências:** `POP_T_118`, `POP_T_182`

## Contexto
Oscilações elétricas e quedas de conectividade no Distrito Industrial de Manaus provocam perda de frames MQTT ou entrega fora de ordem. Sistemas ingênuos que extrapolam o último estado `RUNNING` durante um blecaute inflam artificialmente a Disponibilidade do OEE.

## Decisão
1. **Outbox Persistente `SQLite WAL`:** O coletor de borda grava frames em `SQLite` (`journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=5000`) com manifesto de lote `SHA-256` antes do flush para a camada Bronze `Parquet ZSTD`.
2. **Deduplicação Idempotente & Desempacotamento de `seq`:** Replays pós-queda são deduplicados pela chave `(edge_node_id, device_id, bd_seq, msg_seq, event_ts_utc)` + `payload_sha256`. O contador modular `msg_seq` (`0..255`) é desdobrado em `seq_monotonic` por sessão `(edge_node_id, bd_seq)` com janela `watermark_minutes=15` e estratégia `dbt` `delete+insert`.
3. **Máquina de Estados Anti-Inflação:** Ao receber `NDEATH` com `bd_seq == active_bd_seq`, `DDEATH`, ou expiração de `ttl_seconds` sem *heartbeat*, o intervalo ativo é fechado no último carimbo confiável e o equipamento transita para `COMM_LOSS_UNACCOUNTED` até novo `NBIRTH`/`DBIRTH`. Pacotes `NDEATH` órfãos (`bd_seq < active_bd_seq`) são ignorados de forma auditável.

## Consequências
- **Positivas:** Zero perda de telemetria em quedas de link; Disponibilidade auditável sem mascarar apagões.
- **Trade-offs:** Turnos com blecaute exibem parcela explícita em `comm_loss_unaccounted_sec`.
