"""
Post-solve: extracts model decisions after solve and populates
reporting parameters indexed by order number (i_order).

Generates a multi-tab Excel report:
  - Summary      : global KPIs (costs, distances, deadhead, order counts)
  - Orders       : one row per order (mode, carrier, day, tour)
  - Tours        : one row per daily circuit with full arc sequence,
                   distances (productive + deadhead) and revenue
  - Carrier KPIs : aggregated metrics per carrier/week
"""

from singleton import my_aimms
import pandas as pd
from collections import defaultdict
from datetime import datetime
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

OUTPUT_EXCEL = "post_solve_results.xlsx"

# ── Color palette ─────────────────────────────────────────────────────────────
DARK_BLUE  = "1F3864"
MED_BLUE   = "2E75B6"
ACCENT_GRN = "1E6B3C"
LIGHT_GRN  = "D5E8D4"
LIGHT_AMB  = "FFF3CD"
WHITE      = "FFFFFF"
LIGHT_GREY = "F5F5F5"
MED_GREY   = "D9D9D9"
DARK_TEXT  = "1A1A1A"
DAY_NAMES  = {1: "Monday", 2: "Tuesday", 3: "Wednesday", 4: "Thursday", 5: "Friday"}


# ── openpyxl helpers ──────────────────────────────────────────────────────────
def _fill(h):
    return PatternFill("solid", fgColor=h)

def _font(bold=False, size=10, color=DARK_TEXT, italic=False):
    return Font(name="Arial", bold=bold, size=size, color=color, italic=italic)

def _align(h="left", wrap=False):
    return Alignment(horizontal=h, vertical="center", wrap_text=wrap)

def _border():
    s = Side(style="thin", color=MED_GREY)
    return Border(left=s, right=s, top=s, bottom=s)

def _hdr(ws, row, col, value, width=None, wrap=False):
    c = ws.cell(row=row, column=col, value=value)
    c.font      = _font(bold=True, color=WHITE, size=9)
    c.fill      = _fill(MED_BLUE)
    c.alignment = _align("center", wrap=wrap)
    c.border    = _border()
    if width:
        ws.column_dimensions[get_column_letter(col)].width = width
    return c

def _cell(ws, row, col, value, bg=WHITE, h="left", bold=False,
          color=DARK_TEXT, fmt=None, size=9, wrap=False):
    c = ws.cell(row=row, column=col, value=value)
    c.font      = _font(bold=bold, size=size, color=color)
    c.fill      = _fill(bg)
    c.alignment = _align(h, wrap=wrap)
    c.border    = _border()
    if fmt:
        c.number_format = fmt
    return c

def _title(ws, row, text, n_cols, height=28):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=n_cols)
    c = ws.cell(row=row, column=1, value=text)
    c.font      = _font(bold=True, size=12, color=WHITE)
    c.fill      = _fill(DARK_BLUE)
    c.alignment = _align("center")
    ws.row_dimensions[row].height = height

def _section(ws, row, text, n_cols, height=20):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=n_cols)
    c = ws.cell(row=row, column=1, value=text)
    c.font      = _font(bold=True, size=10, color=WHITE)
    c.fill      = _fill(DARK_BLUE)
    c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[row].height = height


# ═══════════════════════════════════════════════════════════════════════════════
# Read AIMMS model state
# ═══════════════════════════════════════════════════════════════════════════════
def unwrap(d):
    return {(k[0] if isinstance(k, tuple) else k): v for k, v in d.items()}


def read_model_state():
    order_mill = unwrap(my_aimms.p_order_mill.data())
    order_cust = unwrap(my_aimms.p_order_customer.data())
    order_week = unwrap(my_aimms.p_order_week.data())

    v_x    = my_aimms.v_X.data()      # {(l1, l2, driver, day, week, tour): 0/1}
    v_pos  = my_aimms.v_Pos.data()    # {(loc, driver, tour, week): position}
    v_alpha= my_aimms.v_Alpha.data()  # {(mill, cust, week): qty}
    v_d    = my_aimms.v_D.data()      # {(driver, week): 0/1}

    p_dist = my_aimms.p_dist.data()   # {(loc1, loc2): miles}  — all arc types
    p_cost = my_aimms.p_cost.data()   # {(loc1, loc2): $}      — all arc types
    p_add  = my_aimms.p_additional_cost.data()  # {(mill, cust): $/mile}

    try:
        fleet_size = float(my_aimms.p_Fleet_size.data())
    except Exception:
        fleet_size = float(my_aimms.p_Fleet_size)
    try:
        min_rev = float(my_aimms.p_min_weekly_revenue.data())
    except Exception:
        min_rev = float(my_aimms.p_min_weekly_revenue)

    mills     = set(my_aimms.s_Mills.data())
    customers = set(my_aimms.s_Customers.data())
    depots    = set(my_aimms.s_Drivers_Homes.data())
    weeks     = list(my_aimms.s_Weeks.data())

    return {
        "order_mill": order_mill,
        "order_cust": order_cust,
        "order_week": order_week,
        "v_x":        v_x,
        "v_pos":      v_pos,
        "v_alpha":    v_alpha,
        "v_d":        v_d,
        "p_dist":     p_dist,
        "p_cost":     p_cost,
        "p_add":      p_add,
        "fleet_size": fleet_size,
        "min_rev":    min_rev,
        "mills":      mills,
        "customers":  customers,
        "depots":     depots,
        "weeks":      weeks,
    }

# ═══════════════════════════════════════════════════════════════════════════════
# Order assignment logic
# ═══════════════════════════════════════════════════════════════════════════════
def collect_dedicated_arcs(data):
    dedicated = defaultdict(list)
    for key, val in data["v_x"].items():
        if val < 0.5:
            continue
        l1, l2, d, day, w, t = key
        if l1 not in data["mills"] or l2 not in data["customers"]:
            continue
        seq = data["v_pos"].get((l2, d, t, w), 0)
        dedicated[(l1, l2, w)].append({
            "driver": d, "day": int(day), "tour": int(t), "sequence": int(seq)
        })
    return dedicated


def assign_orders(data, dedicated):
    triple_orders = defaultdict(list)
    for o_id in data["order_mill"]:
        triple = (data["order_mill"][o_id],
                  data["order_cust"][o_id],
                  data["order_week"][o_id])
        triple_orders[triple].append(o_id)

    assignment = {}
    for triple, order_ids in triple_orders.items():
        order_ids = sorted(order_ids)
        ded_list  = dedicated.get(triple, [])
        for i, o_id in enumerate(order_ids):
            if i < len(ded_list):
                arc = ded_list[i]
                assignment[o_id] = {
                    "status":   "Dedicated",
                    "driver":   arc["driver"],
                    "day":      arc["day"],
                    "tour":     arc["tour"],
                    "sequence": arc["sequence"],
                }
            else:
                assignment[o_id] = {"status": "Open Market"}
    return assignment


# ═══════════════════════════════════════════════════════════════════════════════
# Write results back to AIMMS
# ═══════════════════════════════════════════════════════════════════════════════
def write_to_aimms(assignment):
    rows_by, rows_day, rows_seq, rows_tour, rows_status = [], [], [], [], []
    for o_id, info in assignment.items():
        rows_status.append({"i_order": o_id, "p_order_status": info["status"]})
        if info["status"] == "Dedicated":
            rows_by.append  ({"i_order": o_id, "p_order_delivered_by":      info["driver"]})
            rows_day.append ({"i_order": o_id, "p_order_delivered_day":     info["day"]})
            rows_seq.append ({"i_order": o_id, "p_order_delivered_sequence": info["sequence"]})
            rows_tour.append({"i_order": o_id, "p_order_delivered_tour":    info["tour"]})

    if rows_status: my_aimms.p_order_status.assign(pd.DataFrame(rows_status))
    if rows_by:     my_aimms.p_order_delivered_by.assign(pd.DataFrame(rows_by))
    if rows_day:    my_aimms.p_order_delivered_day.assign(pd.DataFrame(rows_day))
    if rows_seq:    my_aimms.p_order_delivered_sequence.assign(pd.DataFrame(rows_seq))
    if rows_tour:   my_aimms.p_order_delivered_tour.assign(pd.DataFrame(rows_tour))


# ═══════════════════════════════════════════════════════════════════════════════
# Compute arc-level distances and revenues from v_X
# ═══════════════════════════════════════════════════════════════════════════════
def compute_arc_metrics(data):
    """
    For every active arc (v_X = 1), compute distance and revenue.
    Returns a dict keyed by (driver, week, tour, day) with:
      total_dist, prod_dist, deadhead_dist, revenue
    Also returns fleet-level totals.
    """
    mills     = data["mills"]
    customers = data["customers"]
    p_dist    = data["p_dist"]
    p_cost    = data["p_cost"]

    # Per daily circuit metrics
    circuit_metrics = defaultdict(lambda: {
        "total_dist": 0.0, "prod_dist": 0.0, "revenue": 0.0
    })

    fleet_total_dist = 0.0
    fleet_prod_dist  = 0.0
    fleet_revenue    = 0.0

    for key, val in data["v_x"].items():
        if val < 0.5:
            continue
        l1, l2, driver, day, week, tour = key
        dist = p_dist.get((l1, l2), 0.0)
        cost = p_cost.get((l1, l2), 0.0)

        circuit_key = (driver, week, int(tour), int(day))
        circuit_metrics[circuit_key]["total_dist"] += dist
        circuit_metrics[circuit_key]["revenue"]    += cost

        fleet_total_dist += dist
        fleet_revenue    += cost

        # Productive = mill -> customer arcs only
        if l1 in mills and l2 in customers:
            circuit_metrics[circuit_key]["prod_dist"] += dist
            fleet_prod_dist += dist

    # Compute deadhead per circuit
    for k, m in circuit_metrics.items():
        m["deadhead_dist"] = m["total_dist"] - m["prod_dist"]
        m["deadhead_pct"]  = (m["deadhead_dist"] / m["total_dist"] * 100
                               if m["total_dist"] > 0 else 0.0)

    fleet_deadhead = fleet_total_dist - fleet_prod_dist

    return circuit_metrics, {
        "total_dist":    fleet_total_dist,
        "prod_dist":     fleet_prod_dist,
        "deadhead_dist": fleet_deadhead,
        "dh_pct":        fleet_deadhead / fleet_total_dist * 100 if fleet_total_dist > 0 else 0.0,
        "revenue":       fleet_revenue,
    }


def compute_kpis(data, assignment, fleet_metrics):
    """Global KPIs combining assignment results and fleet metrics."""
    p_add     = data["p_add"]
    p_cost    = data["p_cost"]
    p_dist    = data["p_dist"]
    v_alpha   = data["v_alpha"]

    # Dedicated fleet cost = sum of p_cost over all active arcs
    ded_cost = fleet_metrics["revenue"]

    # OM cost
    om_cost = 0.0
    for key, qty in v_alpha.items():
        if qty < 0.5:
            continue
        mill, cust, week = key
        lane_cost = p_cost.get((mill, cust), 0.0)
        lane_dist = p_dist.get((mill, cust), 0.0)
        add       = p_add.get((mill, cust), 0.0)
        om_cost  += (lane_cost + add * lane_dist) * qty

    # Idle carrier penalty
    n_weeks      = len(data["weeks"])
    active_dw    = sum(1 for v in data["v_d"].values() if v > 0.5)
    inactive_cost= (data["fleet_size"] * n_weeks - active_dw) * data["min_rev"]
    over_daily = sum(float(v) for v in my_aimms.v_dist_over.data().values() if v)
    over_final = sum(float(v) for v in my_aimms.v_last_dist_over.data().values() if v)
    penalty_cost = float(my_aimms.p_dist_penalty_cost.data()) * (over_daily + over_final)
    total_cost = ded_cost + om_cost + inactive_cost + penalty_cost
    
    nb_total = len(assignment)
    nb_ded   = sum(1 for a in assignment.values() if a["status"] == "Dedicated")
    nb_om    = nb_total - nb_ded
    active_drivers = len(set(
        a["driver"] for a in assignment.values() if a["status"] == "Dedicated"
    ))

    return {
        "nb_total":       nb_total,
        "nb_ded":         nb_ded,
        "nb_om":          nb_om,
        "active_drivers": active_drivers,
        "n_weeks":        n_weeks,
        "ded_cost":       ded_cost,
        "om_cost":        om_cost,
        "inactive_cost":  inactive_cost,
        "total_cost":     total_cost,
        **fleet_metrics,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# Build DataFrames
# ═══════════════════════════════════════════════════════════════════════════════
def build_orders_df(data, assignment):
    rows = []
    for o_id, info in assignment.items():
        day_int = info.get("day", 0)
        rows.append({
            "Order Number": o_id,
            "Mill":         str(data["order_mill"][o_id]).replace("_mill", ""),
            "Customer":     str(data["order_cust"][o_id]).replace("_customer", ""),
            "Week":         data["order_week"][o_id],
            "Status":       info["status"],
            "Driver":       info.get("driver", ""),
            "Day_int":      int(day_int) if day_int else 0,
            "Day_name":     DAY_NAMES.get(int(day_int) if day_int else 0, ""),
            "Tour":         info.get("tour", ""),
        })
    return (pd.DataFrame(rows)
            .sort_values(["Week", "Status", "Driver", "Day_int", "Tour"],
                         na_position="last")
            .reset_index(drop=True))


def build_tours_df(data, assignment, circuit_metrics):
    """
    One row per arc travelled (v_X = 1).
    Arc types: Home->Mill, Mill->Customer, Customer->Mill, Customer->Home.
    Columns: Carrier, Week, Tour #, Day (Num), Day (Name),
             From, Arc Type, To, Total Dist. (mi), Revenue ($).
    """
    mills     = data["mills"]
    customers = data["customers"]
    depots    = data["depots"]
    p_dist    = data["p_dist"]
    p_cost    = data["p_cost"]

    # Build a driver->home lookup from p_l_of_d if available, else infer from v_X
    # We use depots set to classify arc types
    rows = []
    for key, val in data["v_x"].items():
        if val < 0.5:
            continue
        l1, l2, driver, day, week, tour = key
        day_int = int(day)
        tour_int = int(tour)

        dist    = p_dist.get((l1, l2), 0.0)
        revenue = p_cost.get((l1, l2), 0.0)

        # Classify arc type
        if l1 in depots and l2 in mills:
            arc_type = "Carrier Home → Mill"
        elif l1 in mills and l2 in customers:
            arc_type = "Mill → Customer (delivery)"
        elif l1 in customers and l2 in mills:
            arc_type = "Customer → Mill"
        elif l1 in customers and l2 in depots:
            arc_type = "Customer → Carrier Home"
        else:
            arc_type = "Other"

        rows.append({
            "Carrier":          driver,
            "Week":             week,
            "Tour #":           tour_int,
            "Day (Num)":        day_int,
            "Day (Name)":       DAY_NAMES.get(day_int, ""),
            "Arc Type":         arc_type,
            "From":             str(l1).replace("_mill", "").replace("_customer", "").replace("_CH", " (Carrier Home)"),
            "To":               str(l2).replace("_mill", "").replace("_customer", "").replace("_CH", " (Carrier Home)"),
            "Total Dist. (mi)": round(dist, 1),
            "Revenue ($)":      round(revenue, 2),
        })

    return (pd.DataFrame(rows)
            .sort_values(["Week", "Carrier", "Tour #", "Day (Num)", "Arc Type"])
            .reset_index(drop=True))


def build_carrier_kpi_df(data, assignment, circuit_metrics):
    """
    One row per (driver, week).
    Aggregates all daily circuits: total dist, productive dist,
    deadhead, revenue across all tours and days.
    """
    # Gather per-driver/week circuits
    drv_circuits = defaultdict(list)
    for (driver, week, tour, day), m in circuit_metrics.items():
        drv_circuits[(driver, week)].append((tour, day, m))

    rows = []
    for (driver, week), circuits in drv_circuits.items():
        # Active days and tours
        days_active  = sorted(set(day for _, day, _ in circuits))
        tours_active = sorted(set(tour for tour, _, _ in circuits))
        days_str     = ", ".join(DAY_NAMES.get(d, "") for d in days_active)

        # Deliveries for this driver/week
        drv_dels = [
            info for o_id, info in assignment.items()
            if info["status"] == "Dedicated"
            and info["driver"] == driver
            and data["order_week"][o_id] == week
        ]
        n_del  = len(drv_dels)
        n_dh   = sum(
            1 + (len([d for d in drv_dels if d["day"] == day and d["tour"] == tour]) - 1) + 1
            for tour, day, _ in circuits
        )

        # Aggregate metrics
        total_dist = sum(m["total_dist"]  for _, _, m in circuits)
        prod_dist  = sum(m["prod_dist"]   for _, _, m in circuits)
        dh_dist    = sum(m["deadhead_dist"] for _, _, m in circuits)
        revenue    = sum(m["revenue"]     for _, _, m in circuits)
        dh_pct     = dh_dist / total_dist * 100 if total_dist > 0 else 0.0

        # Mills and customers served
        mills_served = sorted(set(
            str(data["order_mill"][o_id]).replace("_mill", "")
            for o_id, info in assignment.items()
            if info["status"] == "Dedicated"
            and info["driver"] == driver
            and data["order_week"][o_id] == week
        ))
        custs_served = sorted(set(
            str(data["order_cust"][o_id]).replace("_customer", "")
            for o_id, info in assignment.items()
            if info["status"] == "Dedicated"
            and info["driver"] == driver
            and data["order_week"][o_id] == week
        ))

        rows.append({
            "Carrier":                driver,
            "Week":                   week,
            "# Dedicated Orders":     n_del,
            "# Tours":                len(tours_active),
            "# Active Days":          len(days_active),
            "Active Days":            days_str,
            "# Deliveries":           n_del,
            "# Deadhead Legs":        n_dh,
            "Total Dist. (mi)":       round(total_dist, 1),
            "Productive Dist. (mi)":  round(prod_dist, 1),
            "Deadhead Dist. (mi)":    round(dh_dist, 1),
            "Deadhead (%)":           round(dh_pct, 1),
            "Revenue ($)":            round(revenue, 2),
            "Mills Served":           ", ".join(mills_served),
            "Customers Served":       ", ".join(custs_served),
        })

    return (pd.DataFrame(rows)
            .sort_values(["Week", "Carrier"])
            .reset_index(drop=True))

# ── Solver Log ────────────────────────────────────────────────────────────────
def _sheet_solver_log(wb):
    ws = wb.create_sheet("Solver Log")
    ws.sheet_view.showGridLines = False
    _title(ws, 1, "Solveur — statut par semaine (résolution séparable)", 5)

    # Lecture des paramètres de log depuis AIMMS (clés = semaine)
    log_stat = unwrap(my_aimms.sp_log_stat.data())
    log_nvar = unwrap(my_aimms.p_log_nvar.data())
    log_ncon = unwrap(my_aimms.p_log_ncon.data())
    log_time = unwrap(my_aimms.p_log_time.data())
    log_gap  = unwrap(my_aimms.p_log_gap.data())

    cols = [
        ("Semaine",        10),
        ("Statut",         24),
        ("Gap (%)",        12),
        ("Temps (s)",      12),
        ("Var. entières",  14),
        ("Contraintes",    14),
    ]
    for j, (label, width) in enumerate(cols):
        _hdr(ws, 2, j+1, label, width=width)
    ws.row_dimensions[2].height = 18
    ws.freeze_panes = "A3"

    weeks = sorted(log_stat)
    for i, wk in enumerate(weeks):
        er     = i + 3
        bg     = LIGHT_GREY if i % 2 == 0 else WHITE
        status = str(log_stat.get(wk, ""))
        vals = [
            str(wk),
            status,
            round(float(log_gap.get(wk, 0)), 3),
            round(float(log_time.get(wk, 0)), 1),
            int(log_nvar.get(wk, 0)),
            int(log_ncon.get(wk, 0)),
        ]
        for j, val in enumerate(vals):
            c = ws.cell(row=er, column=j+1, value=val)
            c.font   = _font(size=9)
            c.border = _border()
            c.alignment = _align("center") if j != 1 else _align("left")
            # coloration du statut : vert si Optimal, ambre sinon
            if j == 1:
                if status.lower().startswith("optimal"):
                    c.font = _font(bold=True, size=9, color=ACCENT_GRN)
                    c.fill = _fill(LIGHT_GRN)
                else:
                    c.font = _font(bold=True, size=9, color="8B4513")
                    c.fill = _fill(LIGHT_AMB)
            else:
                c.fill = _fill(bg)
        ws.row_dimensions[er].height = 15
# ═══════════════════════════════════════════════════════════════════════════════
# Excel export
# ═══════════════════════════════════════════════════════════════════════════════
def write_excel(df_orders, df_tours, df_carriers, kpis):
    wb = Workbook()
    wb.remove(wb.active)
    _sheet_summary(wb, kpis)
    _sheet_orders(wb, df_orders)
    _sheet_tours(wb, df_tours)
    _sheet_carriers(wb, df_carriers)
    _sheet_solver_log(wb)
    wb.save(OUTPUT_EXCEL)
    print(f"  Excel report saved → {OUTPUT_EXCEL}")


# ── Summary ───────────────────────────────────────────────────────────────────
def _sheet_summary(wb, kpis):
    ws = wb.create_sheet("Summary")
    ws.sheet_view.showGridLines = False
    _title(ws, 1, "INTERFOR MOPTA 2026 — Operational Performance Report", 8)

    # Date subtitle — execution date (fixed at script run time)
    ws.merge_cells("A2:H2")
    c = ws.cell(row=2, column=1)
    c.value          = f"Generated on {datetime.now().strftime('%B %d, %Y  %H:%M')}"
    c.font           = _font(italic=True, size=9, color=WHITE)
    c.fill           = _fill(MED_BLUE)
    c.alignment      = _align("right")
    ws.row_dimensions[2].height = 18
    ws.row_dimensions[3].height = 8

    # KPI cards
    cards = [
        ("Total Orders",    kpis["nb_total"],                          None,   MED_BLUE),
        ("Dedicated",       kpis["nb_ded"],                            None,   ACCENT_GRN),
        ("Open Market",     kpis["nb_om"],                             None,   "8B4513"),
        ("Active Carriers", kpis["active_drivers"],                    None,   MED_BLUE),
        ("Weeks Planned",   kpis["n_weeks"],                           None,   MED_BLUE),
        ("OM Rate",         kpis["nb_om"]/kpis["nb_total"] if kpis["nb_total"] else 0,
                                                                       "0.0%", "8B4513"),
        ("Dedicated Rate",  kpis["nb_ded"]/kpis["nb_total"] if kpis["nb_total"] else 0,
                                                                       "0.0%", ACCENT_GRN),
    ]
    card_cols = [1, 3, 5, 7, 9, 11, 13]
    for (label, val, fmt, color), col in zip(cards, card_cols):
        ws.merge_cells(start_row=4, start_column=col, end_row=4, end_column=col+1)
        cl = ws.cell(row=4, column=col, value=label)
        cl.font = _font(bold=True, size=9, color=WHITE)
        cl.fill = _fill(color); cl.alignment = _align("center"); cl.border = _border()
        ws.row_dimensions[4].height = 20
        ws.merge_cells(start_row=5, start_column=col, end_row=5, end_column=col+1)
        cv = ws.cell(row=5, column=col, value=val)
        cv.font = _font(bold=True, size=18, color=color)
        cv.fill = _fill(LIGHT_GREY); cv.alignment = _align("center"); cv.border = _border()
        cv.number_format = fmt if fmt else "#,##0"
        ws.row_dimensions[5].height = 36
        for r in [4, 5]:
            ws.cell(row=r, column=col+1).border = _border()

    ws.row_dimensions[6].height = 12

    # Cost breakdown
    _section(ws, 7, "COST BREAKDOWN", 5)
    for j, h in enumerate(["Component", "Value ($)", "% of Total"]):
        _hdr(ws, 8, j+1, h, width=[30, 16, 12][j])
    ws.row_dimensions[8].height = 18

    total = kpis["total_cost"] if kpis["total_cost"] else 1
    cost_data = [
        ("Dedicated fleet cost",    kpis["ded_cost"],      kpis["ded_cost"] / total),
        ("Open Market cost",        kpis["om_cost"],       kpis["om_cost"] / total),
        ("Idle carrier penalty",    kpis["inactive_cost"], kpis["inactive_cost"] / total),
        ("TOTAL COST (Z)",          kpis["total_cost"],    1.0),
    ]
    for i, (label, val, pct) in enumerate(cost_data):
        bg   = LIGHT_GREY if i % 2 == 0 else WHITE
        bold = i == len(cost_data) - 1
        _cell(ws, 9+i, 1, label, bg, bold=bold)
        c2 = _cell(ws, 9+i, 2, val, bg, h="right", bold=bold)
        c2.number_format = "#,##0.00"
        c3 = _cell(ws, 9+i, 3, pct, bg, h="center", bold=bold)
        c3.number_format = "0.0%"
        ws.row_dimensions[9+i].height = 16

    ws.row_dimensions[13].height = 12

    # Distance & deadhead
    _section(ws, 14, "DISTANCES & DEADHEAD", 5)
    for j, h in enumerate(["Metric", "Value (mi)", "% of Total"]):
        _hdr(ws, 15, j+1, h, width=[30, 16, 14][j])
    ws.row_dimensions[15].height = 18

    dt = kpis["total_dist"] if kpis["total_dist"] else 1
    dist_data = [
        ("Total fleet distance",   kpis["total_dist"],    1.0),
        ("Productive distance",    kpis["prod_dist"],     kpis["prod_dist"] / dt),
        ("Deadhead distance",      kpis["deadhead_dist"], kpis["dh_pct"] / 100),
        ("Deadhead %",             kpis["dh_pct"],        None),
    ]
    for i, (label, val, pct) in enumerate(dist_data):
        bg = LIGHT_GREY if i % 2 == 0 else WHITE
        _cell(ws, 16+i, 1, label, bg)
        c2 = _cell(ws, 16+i, 2, val, bg, h="right")
        c2.number_format = "#,##0.0" if i < 3 else "0.0\"%\""
        if pct is not None:
            c3 = _cell(ws, 16+i, 3, pct, bg, h="center")
            c3.number_format = "0.0%"
        else:
            _cell(ws, 16+i, 3, "—", bg, h="center")
        ws.row_dimensions[16+i].height = 16


# ── Orders ────────────────────────────────────────────────────────────────────
def _sheet_orders(wb, df):
    ws = wb.create_sheet("Orders")
    ws.sheet_view.showGridLines = False
    _title(ws, 1, "Order Detail — Post-solve Results", 8)

    cols = [
        ("Order Number", "Order Number",          14),
        ("Mill",         "Mill (Origin)",          26),
        ("Customer",     "Customer (Destination)", 26),
        ("Week",         "Week",                    8),
        ("Status",       "Delivery Mode",          14),
        ("Driver",       "Carrier",                24),
        ("Day_name",     "Delivery Day",           14),
        ("Tour",         "Tour #",                  8),
    ]
    for j, (_, label, width) in enumerate(cols):
        _hdr(ws, 2, j+1, label, width=width)
    ws.row_dimensions[2].height = 18
    ws.freeze_panes = "A3"

    for i, (_, row) in enumerate(df.iterrows()):
        er     = i + 3
        bg     = LIGHT_GREY if i % 2 == 0 else WHITE
        status = row["Status"]
        vals   = [
            str(row["Order Number"]),
            row["Mill"],
            row["Customer"],
            row["Week"],
            status,
            str(row["Driver"]) if row["Driver"] else "—",
            row["Day_name"] if row["Day_name"] else "—",
            int(row["Tour"]) if row["Tour"] != "" else "—",
        ]
        for j, val in enumerate(vals):
            c = ws.cell(row=er, column=j+1, value=val)
            c.font   = _font(size=9)
            c.border = _border()
            c.alignment = _align("center") if j in [3, 6, 7] else _align("left")
            if j == 4:
                if status == "Dedicated":
                    c.font = _font(bold=True, size=9, color=ACCENT_GRN)
                    c.fill = _fill(LIGHT_GRN)
                else:
                    c.value = "Open Market"
                    c.font = _font(bold=True, size=9, color="8B4513")
                    c.fill = _fill(LIGHT_AMB)
            else:
                c.fill = _fill(bg)
        ws.row_dimensions[er].height = 15


# ── Tours ─────────────────────────────────────────────────────────────────────
def _sheet_tours(wb, df):
    ws = wb.create_sheet("Tours")
    ws.sheet_view.showGridLines = False
    _title(ws, 1, "Carrier Tours — One Row per Arc Travelled", 10)

    cols = [
        ("Carrier",           "Carrier",           22),
        ("Week",              "Week",               7),
        ("Tour #",            "Tour #",             7),
        ("Day (Num)",         "Day (Num)",          9),
        ("Day (Name)",        "Day (Name)",        12),
        ("Arc Type",          "Arc Type",          26),
        ("From",              "From",              28),
        ("To",                "To",                28),
        ("Total Dist. (mi)",  "Total Dist. (mi)",  14),
        ("Revenue ($)",       "Revenue ($)",       13),
    ]
    for j, (_, label, width) in enumerate(cols):
        _hdr(ws, 2, j+1, label, width=width)
    ws.row_dimensions[2].height = 18
    ws.freeze_panes = "A3"

    # Arc type color coding
    arc_colors = {
        "Carrier Home → Mill":         ("D6E4F0", MED_BLUE),
        "Mill → Customer (delivery)":  (LIGHT_GRN, ACCENT_GRN),
        "Customer → Mill":             ("EAD1DC", "7B2D8B"),
        "Customer → Carrier Home":     ("FCE4D6", "C0392B"),
        "Other":                       (LIGHT_GREY, DARK_TEXT),
    }

    for i, (_, row) in enumerate(df.iterrows()):
        er  = i + 3
        bg_default = LIGHT_GREY if i % 2 == 0 else WHITE
        arc = row["Arc Type"]
        arc_bg, arc_fg = arc_colors.get(arc, (bg_default, DARK_TEXT))

        for j, (col_key, _, _) in enumerate(cols):
            val = row[col_key]
            c   = ws.cell(row=er, column=j+1, value=val)
            c.font   = _font(size=9)
            c.border = _border()
            # Arc Type column gets its own color; others alternate
            if j == 5:
                c.fill = _fill(arc_bg)
                c.font = _font(bold=True, size=9, color=arc_fg)
                c.alignment = _align("center")
            else:
                c.fill = _fill(bg_default)
                c.alignment = _align("center") if j in [1, 2, 3, 4, 8, 9] else _align("left")
            if col_key == "Total Dist. (mi)":
                c.number_format = "#,##0.0"
            elif col_key == "Revenue ($)":
                c.number_format = "#,##0.00"
        ws.row_dimensions[er].height = 15


# ── Carrier KPIs ──────────────────────────────────────────────────────────────
def _sheet_carriers(wb, df):
    ws = wb.create_sheet("Carrier KPIs")
    ws.sheet_view.showGridLines = False
    _title(ws, 1, "Carrier Performance Summary — Dedicated Fleet", 14)

    cols = [
        ("Carrier",               "Carrier",                22),
        ("Week",                  "Week",                    7),
        ("# Tours",               "# Tours",                 8),
        ("# Active Days",         "# Active Days",          11),
        ("Active Days",           "Active Days",            28),
        ("# Deliveries",          "# Deliveries",           11),
        ("Total Dist. (mi)",      "Total Dist. (mi)",       14),
        ("Productive Dist. (mi)", "Productive Dist. (mi)",  16),
        ("Deadhead Dist. (mi)",   "Deadhead Dist. (mi)",    16),
        ("Deadhead (%)",          "Deadhead (%)",           11),
        ("Revenue ($)",           "Revenue ($)",            13),
        ("Mills Served",          "Mills Served",           35),
        ("Customers Served",      "Customers Served",       35),
    ]
    for j, (_, label, width) in enumerate(cols):
        _hdr(ws, 2, j+1, label, width=width, wrap=True)
    ws.row_dimensions[2].height = 28
    ws.freeze_panes = "A3"

    center_cols = {1, 2, 3, 4, 5, 7, 8, 9, 10, 11}
    for i, (_, row) in enumerate(df.iterrows()):
        er = i + 3
        bg = LIGHT_GREY if i % 2 == 0 else WHITE
        for j, (col_key, _, _) in enumerate(cols):
            val = row[col_key]
            c   = ws.cell(row=er, column=j+1, value=val)
            c.font   = _font(size=9)
            c.fill   = _fill(bg)
            c.border = _border()
            c.alignment = (_align("center") if j in center_cols
                           else _align("left", wrap=True))
            if col_key in ("Total Dist. (mi)", "Productive Dist. (mi)",
                           "Deadhead Dist. (mi)"):
                c.number_format = "#,##0.0"
            elif col_key == "Deadhead (%)":
                c.number_format = "0.0"
            elif col_key == "Revenue ($)":
                c.number_format = "#,##0.00"
        ws.row_dimensions[er].height = 20


# ==================================================================
# Diagnostic des depassements de distance
# Objectif: trancher si les depassements sont rares et petits (gain
# de flotte reel) ou frequents/gros (penalite sous-tarifee vs activation)
# ==================================================================
def summarize_overruns(data, out_path="overrun_diagnostic.txt", eps=1e-6):
    from statistics import median
    from pathlib import Path

    def _scalar(ident):
        try:    return float(ident.data())
        except Exception: return float(ident)

    daily_over = my_aimms.v_dist_over.data()       # {(driver, day, week): miles}
    last_over  = my_aimms.v_last_dist_over.data()  # {(l1,l2,driver,day,week,tour): miles}

    penalty   = _scalar(my_aimms.p_dist_penalty_cost)   # $/mille au-dela du cap
    cap_daily = _scalar(my_aimms.p_max_daily_dist)      # 450
    cap_final = _scalar(my_aimms.p_max_final_lane)      # 100
    min_rev   = _scalar(my_aimms.p_min_weekly_revenue)  # proxy cout d'activation
    ub_daily  = cap_daily                               # ton UB sur v_dist_over
    ub_final  = cap_daily - cap_final                   # ton UB sur v_last_dist_over (350)

    daily_nz = {k: float(v) for k, v in daily_over.items() if v is not None and float(v) > eps}
    last_nz  = {k: float(v) for k, v in last_over.items()  if v is not None and float(v) > eps}

    # denominateur: jour-chauffeurs actifs (au moins un arc ce jour-la)
    active_dd = {(drv, day, wk)
                 for (l1, l2, drv, day, wk, t), val in data["v_x"].items() if val > 0.5}
    n_active_dd = len(active_dd)

    def _stats(vals):
        if not vals: return dict(n=0, total=0.0, mean=0.0, med=0.0, mx=0.0)
        return dict(n=len(vals), total=sum(vals), mean=sum(vals)/len(vals),
                    med=median(vals), mx=max(vals))

    d = _stats(list(daily_nz.values()))
    l = _stats(list(last_nz.values()))
    d_at_ub = sum(1 for v in daily_nz.values() if v >= ub_daily - 1.0)
    l_at_ub = sum(1 for v in last_nz.values()  if v >= ub_final - 1.0)

    total_penalty = penalty * (d["total"] + l["total"])
    dw_equiv = total_penalty / min_rev if min_rev > 0 else 0.0

    L = []
    def add(s): L.append(s)
    add("=" * 64)
    add("DIAGNOSTIC DEPASSEMENTS DE DISTANCE")
    add("=" * 64)
    add(f"Penalite (p_dist_penalty_cost)      : {penalty:.0f} $/mille")
    add(f"Cap journalier / UB v_dist_over     : {cap_daily:.0f} / {ub_daily:.0f} mi")
    add(f"Cap derniere lane / UB v_last_over  : {cap_final:.0f} / {ub_final:.0f} mi")
    add(f"Cout activation (min_weekly_rev)    : {min_rev:.0f} $")
    add(f"Jour-chauffeurs actifs (total)      : {n_active_dd}")
    add("")
    add("-- Depassement JOURNALIER (v_dist_over) --")
    pct = f"  ({100*d['n']/n_active_dd:.1f}% des jour-chauffeurs actifs)" if n_active_dd else ""
    add(f"  jours en depassement        : {d['n']}{pct}")
    add(f"  milles depasses (total)     : {d['total']:.0f}")
    add(f"  par depassement moy/med/max : {d['mean']:.0f} / {d['med']:.0f} / {d['mx']:.0f}")
    add(f"  colles au plafond dur ({ub_daily:.0f}) : {d_at_ub}")
    add("")
    add("-- Depassement DERNIERE LANE (v_last_dist_over) --")
    add(f"  lanes finales en depassement : {l['n']}")
    add(f"  milles depasses (total)      : {l['total']:.0f}")
    add(f"  par depassement moy/med/max  : {l['mean']:.0f} / {l['med']:.0f} / {l['mx']:.0f}")
    add(f"  collees au plafond dur ({ub_final:.0f}) : {l_at_ub}")
    add("")
    add("-- Par semaine (depassement journalier) --")
    per_wk = defaultdict(lambda: [0, 0.0])
    for (drv, day, wk), v in daily_nz.items():
        per_wk[wk][0] += 1
        per_wk[wk][1] += v
    for wk in sorted(per_wk):
        n_wk, tot_wk = per_wk[wk]
        add(f"  semaine {wk}: {n_wk} jours, {tot_wk:.0f} mi")
    add("")
    add("-- Lecture economique --")
    add(f"  penalite totale payee : {total_penalty:.0f} $")
    add(f"  = equivalent activation : {dw_equiv:.2f} chauffeur-semaine(s)")
    add("")
    freq = d["n"] + l["n"]
    if freq == 0:
        add("VERDICT: aucun depassement. Caps souples inactifs dans cette solution")
        add("(equivaut au cap dur). Le gain de flotte, s'il existe, vient d'ailleurs.")
    elif (n_active_dd and d["n"]/max(n_active_dd, 1) > 0.25) or d_at_ub > 0 or l_at_ub > 0:
        add("VERDICT: depassements frequents et/ou colles au plafond. Signal que")
        add(f"{penalty:.0f} $/mille est sous-tarife vs l'activation, ou que l'UB sert")
        add("de bequille. Monte p_dist_penalty_cost et/ou resserre l'UB, puis")
        add("recompare le nb de chauffeurs a tolerance MIP egale.")
    else:
        add("VERDICT: depassements rares et petits. Gain de flotte plausiblement")
        add("reel (efficacite), pas un artefact de sous-tarification.")

    text = "\n".join(L)
    print(text)
    Path(out_path).write_text(text, encoding="utf-8")
    return daily_nz, last_nz


# ═══════════════════════════════════════════════════════════════════════════════
# Console diagnostic
# ═══════════════════════════════════════════════════════════════════════════════
def diagnostic(kpis):
    print("=" * 62)
    print("POST-SOLVE DIAGNOSTIC")
    print("=" * 62)
    print(f"Total orders       : {kpis['nb_total']}")
    print(f"  Dedicated        : {kpis['nb_ded']}")
    print(f"  Open Market      : {kpis['nb_om']}")
    print(f"Active carriers    : {kpis['active_drivers']}")
    print(f"Total fleet dist.  : {kpis['total_dist']:,.0f} mi")
    print(f"  Productive       : {kpis['prod_dist']:,.0f} mi")
    print(f"  Deadhead         : {kpis['deadhead_dist']:,.0f} mi ({kpis['dh_pct']:.1f}%)")
    print(f"Dedicated cost     : ${kpis['ded_cost']:,.2f}")
    print(f"OM cost            : ${kpis['om_cost']:,.2f}")
    print(f"Idle penalty       : ${kpis['inactive_cost']:,.2f}")
    print(f"TOTAL COST (Z)     : ${kpis['total_cost']:,.2f}")
    print("=" * 62)


# ═══════════════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════════════
def main():
    data            = read_model_state()
    dedicated       = collect_dedicated_arcs(data)
    assignment      = assign_orders(data, dedicated)
    circuit_metrics, fleet_metrics = compute_arc_metrics(data)
    kpis            = compute_kpis(data, assignment, fleet_metrics)

    write_to_aimms(assignment)

    df_orders   = build_orders_df(data, assignment)
    df_tours    = build_tours_df(data, assignment, circuit_metrics)
    df_carriers = build_carrier_kpi_df(data, assignment, circuit_metrics)

    write_excel(df_orders, df_tours, df_carriers, kpis)
    summarize_overruns(data)
    diagnostic(kpis)


if __name__ == "__main__":
    main()