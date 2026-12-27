# 01 · Soft distance limits

This experiment prices excess mileage at $100 per mile. The historical comparison uses two slack settings. The archived logs show an attempted MIP start that yielded no initial solution in either week for each setting. They do not establish that starts were disabled.

| Run label | Workbook | Solver trace | Mileage diagnostic |
|---|---|---|---|
| 10 miles | [Excel](10mi/results.xlsx) | [CPLEX](10mi/cplex.log) | [Overruns](10mi/overruns.txt) |
| 350 miles | [Excel](350mi/results.xlsx) | [CPLEX](350mi/cplex.log) | [Overruns](350mi/overruns.txt) |

The [shared experimental source](../../experiments/soft-caps) includes the greedy procedure. No separate historical source for these controls was supplied. The archived bounds are both 10 miles. Treat 350 miles as a historical run label. See [parameter discrepancies](../../ERRATA.md).
