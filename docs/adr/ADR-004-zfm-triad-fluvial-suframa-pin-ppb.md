# ADR-004: Tríade de Domínio ZFM (Logística Fluvial, Suframa PIN 120d & PPB)

- **Status:** Aceito
- **Data:** 2026-12-02
- **Referências:** `POP_B_117`, `POP_B_119`, `POP_T_177`, `POP_B_180`

## Contexto
No PIM, paradas de linha por falta de insumos durante a vazante amazônica custam `> R$ 500.000/dia`, enquanto a falta de internamento do PIN no SIMNAC/SEFAZ-AM em até 120 dias ou o descumprimento do Processo Produtivo Básico (PPB) gera glosas retroativas de IPI, ICMS e PIS/COFINS com multas acima de `30%`.

## Decisão
1. **Conector Dual Offline-Safe (`POP_T_177`):** O módulo `gateways/` lê artefatos Parquet de `../public-data-gateway` quando presente em `GitOps/`, com *fallback* transparente para fixtures determinísticas em `data/reference/` (`seed=42`, custo `$0/mês`, zero rede em CI).
2. **Estoque de Segurança Fluvial Dinâmico (`POP_B_117`):** Quando a cota hidrológica (`ANA/SNIRH`) cai abaixo de `16,0m` em Manaus (restrição no Passo da Eva / transbordo em Itacoatiara), o *lead time* ajusta de `16d` para `38d..48d`, recalculando `ss_dynamic_units = CEIL(Z * SQRT(LT_seasonal * sigma_D^2 + D_avg^2 * sigma_LT^2))`, `rop_units` e emitindo `LINE_STARVATION_RISK`.
3. **Compliance Suframa PIN 120d & PPB (`POP_B_119`):** Contagem regressiva desde `nfe_issue_date` (`INTERNADO_OK`, `WARN_LT_30D`, `CRITICAL_LT_15D`, `EXPIRED_GLOSA_RISK`) com exposição fiscal em `DECIMAL(18,4)`, somada à verificação física das etapas PPB na telemetria OT e do teto técnico de refugo BOM.

## Consequências
- **Positivas:** Integra risco físico de chão de fábrica ao risco logístico e fiscal em um único Star Schema.
- **Trade-offs:** Exige sincronização periódica das tabelas de referência BOM/PPB e alíquotas fiscais sintéticas.
