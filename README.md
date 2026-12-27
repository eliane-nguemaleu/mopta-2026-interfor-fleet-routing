# Optimizing Dedicated Fleet Routing and Carrier Scheduling

**Éliane Nguemaleu · Université Laval**
2nd place, solo entry · AIMMS–MOPTA 2026 · Interfor challenge

[Model](AIMMS_MOPTA_2026/MainProject/AIMMS-MOPTA%202026.ams) · [Python reporting](AIMMS_MOPTA_2026/post_solve.py) · [Final slides](docs/MOPTA-2026-finals.pptx) · [Report](docs/original-report.pdf) · [Corrections](ERRATA.md)

## Which loads should the fleet carry?

Interfor’s planning problem covers **1,000 lumber deliveries, 20 carriers and two weeks**. Assigning a load to the dedicated fleet also means finding a route that gets the driver home within the distance limits. Sending it to the open market can leave a carrier idle while the minimum revenue guarantee still applies.

I built a mixed-integer linear model in AIMMS, solved it with CPLEX and used Python to turn the routes into order assignments and carrier performance reports. The WebUI lets planners inspect routes, costs and individual orders.

| Baseline cost | Dedicated loads | Outsourced loads | Active carriers | Final week MIP gap |
|---:|---:|---:|---:|---:|
| $1,471,423.87 | 70 | 930 | 15 of 20 | 1.20% |

![AIMMS dashboard showing a carrier route, costs and order assignments](docs/results.png)

## What changes the dispatch plan?

**Which rule should a planner revisit first?** Raising the maximum distance for the final return leg from 100 to 800 miles moved 50 additional orders onto the dedicated fleet and reduced modeled cost by $9,594 over two weeks. Before changing the rule, a planner would need to assess its operational purpose and check whether market rates and fleet costs include comparable expenses.

| Maximum return leg | Fleet orders | Open-market share | Active carriers |
|---|---:|---:|---:|
| 100 miles | 70 | 93% | 15 |
| 800 miles | 120 | 88% | 19 |

Source: finals slides 7, 11 and 15. Order counts follow from the reported shares. These are scenario estimates, not realized savings. The figures have not been reproduced from this source snapshot.

## Study design and results

Each configuration links to its source material, workbooks and available diagnostics. The study covers 1,000 orders across two weeks. Objectives include applicable penalties. Time settings are per weekly solve.

**Experiment sequence.** The author changed the slack bounds directly in AIMMS. Both 01 runs preceded the implementation of the greedy Python heuristic. The 02 runs tested that heuristic on the 350-mile setting. The table lists historical settings. The archived experimental project contains the later heuristic and currently sets both slack bounds to 10 miles.

| Configuration | Historical setting | Fleet orders | Open market | Penalty | Total cost |
|---|---|---:|---:|---:|---:|
| [00 · Baseline](results/00-baseline/) | Hard limits, 1,800 s | 70 | 93.0% | $0 | $1,471,423.87 |
| [01 · Soft caps, no custom heuristic](results/01-soft-caps/) | 10 mi, 700 s | 68 | 93.2% | $960 | $1,477,658.53 |
| [01 · Soft caps, no custom heuristic](results/01-soft-caps/) | 350 mi, 700 s | 18 | 98.2% | $0 | $1,514,158.79 |
| [02 · Greedy start](results/02-greedy-start/) | 350 mi, 700 s | 53 | 94.7% | $92,670 | $1,591,030.25 |
| [02 · Greedy start](results/02-greedy-start/) | 350 mi, 1,800 s | 64 | 93.6% | $79,660 | $1,569,903.08 |

The hard-cap plan had the lowest observed objective. These runs compare feasible plans under different solve conditions. An [additional comparison log](results/other/unmatched-comparison.log) is excluded because it could not be matched to these runs.

## Model scope and experiments

The competition model limits each carrier to one out-and-back tour per week. This limits routing flexibility. The solve prioritizes branching on carrier activation variables (priority 1,000). A branching priority guides search without supplying an initial solution.

The hard-cap base case uses no custom initialization heuristic. Slide 13 separately evaluates soft distance limits before and after the greedy heuristic was added. In both greedy runs, the start yielded a solution in week 3 only. Neither soft variant improved on the base objective in those runs. See the [experimental Python heuristic](experiments/soft-caps/initial_solution.py) and [run details and corrections](ERRATA.md).

## From orders to decisions

1. [Python input preparation](AIMMS_MOPTA_2026/read_input_data.py) groups orders by ISO delivery week and separates mills, customer sites and carrier homes even when they share a city.
2. [AIMMS formulation](AIMMS_MOPTA_2026/MainProject/AIMMS-MOPTA%202026.ams) solves a mixed-integer linear program one week at a time with CPLEX. The author confirmed a baseline time limit of 1,800 seconds per week and the model specifies a 1.5% relative optimality tolerance. To match the historical run, change MIP_Time_Limit in MainExecution from 1,300 to 1,800 in a working copy and check the CPLEX log.
3. [Python reporting](AIMMS_MOPTA_2026/post_solve.py) matches dedicated movements to individual orders by origin, destination and week. Within a group it assigns sorted order IDs to available dedicated movements, then labels remaining orders as open market. This step translates the solution into dispatch records after optimization.
4. The AIMMS WebUI and Excel report expose the resulting orders, tours and carrier metrics.

## Run the baseline

Open AIMMS_MOPTA_2026/AIMMS_MOPTA_2026.aimms in AIMMS with CPLEX and Python Bridge available. The project references AIMMS 26.1.4.12 (x64). Python 3.13 dependencies are declared in pyproject.toml and uv.lock. If provisioning manually, run `uv sync --frozen` from the project directory.

Keep the supplied workbook alongside the project file. In WebUI select **Upload Data**, then **Control Panel → Solve**. Inspect **Results** and the generated post_solve_results.xlsx. Keep generated outputs out of version control.

## Data and attribution

Fergus Hathorn provided the [official starter project](https://github.com/fhathorn/mopta-26) for the [Interfor challenge](https://coral.ise.lehigh.edu/mopta2026/competition/). I adapted the starter project for the routing model, the post-solve analysis and the later greedy initialization experiment. This snapshot includes my working copy of the competition workbook. The loader expects Locations_Edited, Order_Edited, Lanes_Edited and Carriers. Verify those tabs before replacing it with an upstream copy.

## Independent checks

From the repository root run `python -m unittest discover -s tests -v`. These standard-library checks exercise the original assignment function in isolation and verify workbook structure. Full optimization and UI validation require AIMMS.
