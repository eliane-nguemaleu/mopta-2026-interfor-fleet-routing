# 01 · Soft distance limits

This experiment prices excess mileage at $100 per mile. I tested both settings before implementing the greedy Python heuristic. Each weekly solve had a 700-second time limit. The archived logs show an attempted MIP start that yielded no initial solution in either week for each setting. A CPLEX start message alone does not identify the source of the candidate values.

| Run label | Workbook | Solver trace | Mileage diagnostic |
|---|---|---|---|
| 10 miles | [Excel](10mi/results.xlsx) | [CPLEX](10mi/cplex.log) | [Overruns](10mi/overruns.txt) |
| 350 miles | [Excel](350mi/results.xlsx) | [CPLEX](350mi/cplex.log) | [Overruns](350mi/overruns.txt) |

The [later experimental source](../../experiments/soft-caps) includes the greedy procedure. The repository contains only the later version of the soft-cap model. The archived bounds are both 10 miles. Treat 350 miles as a historical run label. See [parameter discrepancies](../../ERRATA.md).
