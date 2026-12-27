# Optimizing Dedicated Fleet Routing and Carrier Scheduling

**Éliane Nguemaleu · Université Laval**
2nd place, solo entry · AIMMS–MOPTA 2026 · Interfor challenge

[Model](AIMMS_MOPTA_2026/MainProject/AIMMS-MOPTA%202026.ams) · [Python reporting](AIMMS_MOPTA_2026/post_solve.py) · [Final slides](docs/MOPTA-2026-finals.pptx) · [Report](docs/original-report.pdf) · [Corrections](ERRATA.md)

## Which loads should the fleet carry?

Interfor’s planning problem covers **1,000 lumber deliveries, 20 carriers and two weeks**. Assigning a load to the dedicated fleet also means finding a route that gets the driver home within the distance limits. Sending it to the open market can leave a carrier idle while the minimum revenue guarantee still applies.

I built a mixed-integer linear model in AIMMS, solved it with CPLEX and used Python to turn the routes into order assignments and carrier performance reports. The WebUI lets planners inspect routes, costs and individual orders.

## Findings

The baseline model produced a feasible plan for all 1,000 deliveries. The final weekly solve ended with a 1.20% optimality gap. Under the competition’s cost assumptions, open-market carriers accounted for the largest share of transportation costs.

The minimum weekly revenue guarantee and the maximum distance allowed on the final return leg had the strongest influence on the plan. Relaxing the return-leg limit increased use of the dedicated fleet.

The fleet-size recommendation depends on how costs are measured. A fair comparison would account for the cost of coordinating outsourced loads and distinguish empty miles from loaded miles. The available data did not resolve that comparison.

[Report, section 8](docs/original-report.pdf#page=14) · [Final presentation, slides 14–15](docs/MOPTA-2026-finals.pptx)

![AIMMS dashboard showing a carrier route, costs and order assignments](docs/results.png)

## Model scope and experiments

The competition model limits each carrier to one out-and-back tour per week. This limits routing flexibility. The solve prioritizes branching on carrier activation variables (priority 1,000). A branching priority guides search without supplying an initial solution.

The hard-cap base case uses no custom initialization heuristic. Slide 13 compares the soft-cap runs with and without the greedy heuristic. In both greedy runs, the start yielded a solution in week 3 only. Neither soft variant improved on the base objective in those runs. See the [experimental Python heuristic](experiments/soft-caps/initial_solution.py) and [run details and corrections](ERRATA.md).

[Baseline results](results/00-baseline/) · [Soft caps](results/01-soft-caps/) · [Greedy initialization](results/02-greedy-start/)

## From orders to decisions

1. [Python input preparation](AIMMS_MOPTA_2026/read_input_data.py) groups orders by ISO delivery week and separates mills, customer sites and carrier homes even when they share a city.
2. [AIMMS formulation](AIMMS_MOPTA_2026/MainProject/AIMMS-MOPTA%202026.ams) solves a mixed-integer linear program one week at a time with CPLEX. The baseline runs used a time limit of 1,800 seconds per week and a relative MIP optimality tolerance of 1.5%. To match the historical run, change MIP_Time_Limit in MainExecution from 1,300 to 1,800 in a working copy and check the CPLEX log.
3. [Python reporting](AIMMS_MOPTA_2026/post_solve.py) matches dedicated movements to individual orders by origin, destination and week. Within a group it assigns sorted order IDs to available dedicated movements, then labels remaining orders as open market. This step translates the solution into dispatch records after optimization.
4. The AIMMS WebUI and Excel report expose the resulting orders, tours and carrier metrics.

## Run the baseline

Open AIMMS_MOPTA_2026/AIMMS_MOPTA_2026.aimms in AIMMS with CPLEX and Python Bridge available. The project references AIMMS 26.1.4.12 (x64). Python 3.13 dependencies are declared in pyproject.toml and uv.lock. If provisioning manually, run `uv sync --frozen` from the project directory.

Keep the supplied workbook alongside the project file. In WebUI select **Upload Data**, then **Control Panel → Solve**. Inspect **Results** and the generated post_solve_results.xlsx. Keep generated outputs out of version control.

## Data and attribution

Fergus Hathorn provided the [official starter project](https://github.com/fhathorn/mopta-26) for the [Interfor challenge](https://coral.ise.lehigh.edu/mopta2026/competition/). I adapted the starter project for the routing model, the post-solve analysis and the later greedy initialization experiment. This snapshot includes my working copy of the competition workbook. The loader expects Locations_Edited, Order_Edited, Lanes_Edited and Carriers. Verify those tabs before replacing it with an upstream copy.

## Independent checks

From the repository root run `python -m unittest discover -s tests -v`. These standard-library checks exercise the original assignment function in isolation and verify workbook structure. Full optimization and UI validation require AIMMS.
