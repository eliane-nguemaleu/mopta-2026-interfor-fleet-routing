# Corrections and run provenance

The [May report](docs/original-report.pdf) is preserved as submitted. The original base workbook (post_solve_results.xlsx, first sheet) gives these components rounded to cents.

| Base cost | Report, table 5 | Workbook |
|---|---:|---:|
| Dedicated | 117,646.36 | 117,649.36 |
| Open market | 1,193,774.51 | 1,293,774.51 |
| Inactive | 60,000.00 | 60,000.00 |
| Stated total | 1,471,423.87 | 1,471,423.87 |

The workbook components sum to the stated total. Slide 7 also understates dedicated cost by $3 at whole-dollar precision. The 1.20% gap and 373.25 s in table 4 refer to the final weekly solve. The baseline used a time limit of 1,800 seconds per week, as reported in Section 4.1 and on slide 6. The archived source retains its 1,300 s setting.

## Historical experiments

I adjusted the slack bounds directly in AIMMS and set the time limit under **AIMMS Options → Solvers general → Stop criteria → Time limit**. Both soft-cap comparisons (10 and 350 miles) preceded the implementation of the greedy heuristic. The subsequent 350-mile runs used the heuristic with 700 and 1,800 seconds per weekly solve.

For replication, inspect the explicit MIP_Time_Limit assignment in MainExecution as well as the options dialog. Check CPXPARAM_TimeLimit in each solver log to confirm the effective setting. The archived experimental source specifies 700 seconds.

[Selected CPLEX log lines](docs/evidence) preserve solve order within each file. The table uses the final cumulative objective, not the sum of both solves. Labels come from the filenames and finals slide 13. Logged results do not establish which exact source revision produced them.

| Run | Week 3 gap | Week 4 gap | Objective ($) |
|---|---:|---:|---:|
| 10-mile file | 2.83% | 1.44% | 1,477,658.53 |
| 350-mile comparison | 3.99% | 3.82% | 1,514,158.79 |
| Greedy experiment, 700 s setting | 12.98% | 3.50% | 1,591,030.25 |
| Greedy experiment, 1,800 s setting | 11.18% | 3.26% | 1,569,903.08 |

Slide 13 gives 3.83% for the second comparison gap. The log gives 3.82%. CPLEX processed a start in both comparison weeks without obtaining an initial solution. These messages do not establish the origin of the starts. The comparison concerns use of the custom Python heuristic. In both greedy runs, the first start yielded a solution. CPLEX retained the second start for possible repair. The logs do not explain why the second start failed. These runs cannot isolate the effect of the heuristic.

## Reviewing the experimental snapshot

Copy the base input workbook beside the experimental .aimms file before opening that project. The archived source uses 700 s and [0,10] for both distance slacks. The Python overrun report derives upper bounds from mileage parameters instead of reading the variable bounds. Its 450/350 display cannot establish run settings. Do not expect the archived configuration to reproduce slide 13.

After data loading, invoke InitialSolution in AIMMS before MainExecution to populate p_initial_* via initial_solution.py. `MainExecution` does not call `InitialSolution` directly. Verify parameter values and solver messages for each week. The greedy procedure chooses a reachable mill by repositioning distance and partitions arcs by count across days. Check daily mileage and return legs independently before attributing a failed start to a specific constraint.
