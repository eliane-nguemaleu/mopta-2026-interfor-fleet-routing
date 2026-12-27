# 00 · Hard distance limits

[Model and Python scripts](../../AIMMS_MOPTA_2026) · [Results workbook](post_solve_results.xlsx) · [Report](../../docs/original-report.pdf)

The reference MILP enforces 450 miles per day and 100 miles on the final return leg. No custom heuristic supplies the initial solution. The objective includes fleet travel, outsourced loads and idle carriers. The workbook reconciles the [report corrections](../../ERRATA.md). The reported 1.20% gap concerns the last weekly solve.

The author confirmed a 1,800-second limit per week. The archived MainExecution sets MIP_Time_Limit to 1,300 seconds. Set it to 1,800 in a working copy for replication. The reported 373.25 seconds is elapsed solve time for the final week.
