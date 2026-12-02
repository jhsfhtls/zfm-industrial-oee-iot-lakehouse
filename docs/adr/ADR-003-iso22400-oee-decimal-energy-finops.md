# ADR-003: Invariantes Algébricos ISO 22400 & FinOps Energético DECIMAL(18,4)

- **Status:** Aceito
- **Data:** 2026-12-02
- **Referências:** `POP_T_118`, `POP_B_180`

## Contexto
Divergências entre apontamentos manuais, tempos de ciclo nominais defasados no ERP e cálculos em ponto flutuante (`float` IEEE 754) geram relatórios de OEE inconsistentes com a norma ISO 22400-2 e distorcem centavos na apuração de custo energético e exposição tributária.

## Decisão
1. **Decomposição Exata ISO 22400-2:**
   - `Total_Shift_Sec = Planned_Down_Sec (PDT) + Planned_Busy_Sec (PBT)`
   - `Operating_Sec (OT) = PBT - Unplanned_Down_Sec (UDT) - Comm_Loss_Unaccounted_Sec` (`0 <= OT <= PBT`; quando `PBT == 0`, `Availability` e `OEE` retornam `NULL`).
   - `Availability (A) = OT / PBT`; `Performance_Raw (P_raw) = (Ideal_Cycle_Time_Sec * Produced_Count) / OT`; `Quality (Q) = Good_Count / Produced_Count`.
2. **Transparência em `P_raw > 1.0` (`DQ_SPEED_ANOMALY`):** Proibido truncar `Performance > 1.0` silenciosamente. Quando `P_raw > 1.0`, aciona-se `dq_speed_anomaly = TRUE`, preservando `performance_raw` ao lado de `performance_capped_100 = LEAST(performance_raw, 1.0)`.
3. **Invariante Algébrico & Precisão Decimal:** Valida-se via `hypothesis` e `dbt test` que `abs((A * P_raw * Q) - ((Good_Count * Ideal_Cycle_Time_Sec) / PBT)) <= 1e-6`, além de `TEEP`, `MTBF` e `MTTR`. Todos os cálculos monetários de tarifa horo-sazonal `ANEEL/ONS` (*ponta* `18:00–20:59 America/Manaus` vs. *fora-ponta*) e `kWh` usam `DECIMAL(18,4)` (`ROUND_HALF_EVEN`, zero `float`).

## Consequências
- **Positivas:** Auditoria matemática fechada entre OEE e peças boas produzidas; precisão contábil exata em BRL.
- **Trade-offs:** Exige tratamento explícito de *rollover* de medidores acumulativos de `kWh`.
