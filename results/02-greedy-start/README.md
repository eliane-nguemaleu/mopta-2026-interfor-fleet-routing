# 02 · Soft distance limits with a greedy MIP start

[Python heuristic](../../experiments/soft-caps/initial_solution.py) · [AIMMS project](../../experiments/soft-caps) · [Construction diagnostic](greedy-diagnostic.txt)

The heuristic builds tours sequentially, favoring short empty moves to the next mill. It segments arcs by count across days. CPLEX obtained an initial solution in week 3 and retained the week 4 start for possible repair. The trace gives no definitive explanation for the difference.

- [Combined solver trace](cplex-700-and-1800s.log) covers two weekly solves per time setting. The final objective is cumulative.
- **700 s** — [Finals slide 13](../../docs/MOPTA-2026-finals.pptx) reports the allocation and penalty. The archive includes an Excel workbook only for the 1,800-second run in this series.
- **1,800 s** — [Workbook](results-1800s.xlsx) and [distance penalties](overruns-1800s.txt). The workbook total includes $79,660 in penalties in addition to the three operating cost components.

At the 700 s setting, the fleet handled 53 orders versus 18 in the 350-mile comparison. Lower operating costs did not offset the $92,670 penalty. The different gaps and start behavior limit causal conclusions.
