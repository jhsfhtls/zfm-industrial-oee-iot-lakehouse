# ADR-001: Isolamento Purdue (ISA-95) & Fronteira DMZ Unidirecional Sparkplug B v3.0

- **Status:** Aceito
- **Data:** 2026-12-02
- **Referências:** `POP_T_118`, `POP_T_154`, `POP_T_009`

## Contexto
Plantas industriais do Polo Industrial de Manaus (PIM) operam CLPs heterogêneos (Siemens S7, Rockwell Allen-Bradley, Omron) em redes OT isoladas (Níveis 0–2 do Modelo Purdue). Conexões de entrada da camada analítica IT para os CLPs ampliam a superfície de ataque (ransomware e comandos indevidos de parada/atuação).

## Decisão
1. **Fronteira Unidirecional na DMZ (Nível 3.5 — *Outbound-Only*):** O gateway de borda lê tags OPC-UA (`ns=2;s=PIM_MANAUS.<Line>.<Workcenter>.<Tag>`) nos Níveis 0–2 e publica exclusivamente de saída no Unified Namespace (UNS) MQTT **Eclipse Sparkplug B v3.0** (`spBv1.0/PIM_MANAUS/<MSG_TYPE>/<edge_node_id>/<device_id>`).
2. **Proibição de Comandos por Contrato & Teste Estático:** O enum `SparkplugMsgType` e o contrato `sparkplug_telemetry.odcs.yaml` aceitam apenas `NBIRTH`, `DBIRTH`, `NDATA`, `DDATA`, `NDEATH` e `DDEATH`. Envelopes `NCMD`/`DCMD` ou sockets de retorno ao chão de fábrica são rejeitados em runtime (`OutboundOnlyViolationError`) e auditados por testes estáticos.
3. **Simulador Determinístico (`seed=42`, `America/Manaus`):** Quatro famílias fabris (`SMT_PICK_PLACE`, `WAVE_SOLDERING`, `INJECTION_MOLDING`, `QA_TEST_BENCH`) são modeladas de forma 100% sintética e determinística.

## Consequências
- **Positivas:** Risco zero de escrita acidental em CLPs; reprodutibilidade total em CI offline sem hardware físico.
- **Trade-offs:** Atuação ou reset de ordens no chão de fábrica permanece fora de escopo (leitura analítica pura).
