"""
Heuristique de warm-start gloutonne (Greedy) pour MOPTA 2026.

L'algorithme évite l'explosion combinatoire en assignant les tournées de manière
séquentielle :
1. Pour chaque semaine, on itère sur les conducteurs.
2. Pour chaque conducteur, on tente de construire UNE tournée valide par
   construction inversée (en verrouillant le meilleur choix à chaque étape).
3. Dès qu'une tournée est validée, les commandes sont déduites de l'inventaire.
4. On s'arrête quand la taille de la flotte (fleet_size) est atteinte.
"""

from singleton import my_aimms
import pandas as pd
from collections import defaultdict, Counter
import math

# ---------------------------------------------------------------------------
# Lecture AIMMS
# ---------------------------------------------------------------------------

def read_aimms_data():
    drivers   = list(my_aimms.s_Drivers.data())
    mills     = list(my_aimms.s_Mills.data())
    customers = list(my_aimms.s_Customers.data())
    weeks     = sorted(my_aimms.s_Weeks.data())
    days      = sorted(my_aimms.s_Days.data())

    params = {
        'fleet_size':     int(my_aimms.p_Fleet_size.data()),
        'max_daily_dist': float(my_aimms.p_max_daily_dist.data()),
        'min_weekly_rev': float(my_aimms.p_min_weekly_revenue.data()),
        'deadhead_pct':   float(my_aimms.p_deadhead_percentage.data()),
        'max_final_lane': float(my_aimms.p_max_final_lane.data()),
        'max_lane_per_day': int(my_aimms.p_max_lane_per_day.data()),
    }

    dist   = dict(my_aimms.p_dist.data())
    cost   = dict(my_aimms.p_cost.data())
    orders = dict(my_aimms.p_ord.data())
    
    try:
        add_cost = dict(my_aimms.p_additional_cost.data())
    except:
        add_cost = {}

    raw_home = my_aimms.p_l_of_d.data()
    home_of  = {(k[0] if isinstance(k, tuple) else k): v
                for k, v in raw_home.items()}

    # Reconstruction propre de s_Lanes
    lanes = set()
    for m in mills:
        for c in customers:
            lanes.add((m, c))
            lanes.add((c, m))
    for c in customers:
        for h in home_of.values():
            lanes.add((c, h))
    for h in home_of.values():
        for m in mills:
            lanes.add((h, m))
    real_lanes = set(my_aimms.s_Lanes.data())
    lanes_check = {
        'reconstruit': len(lanes),
        'reel':        len(real_lanes),
        'hors_domaine': len(lanes - real_lanes),
        'echantillon': list(real_lanes)[:2],
    }

    return {
        'drivers': drivers, 'mills': mills, 'customers': customers,
        'weeks': weeks, 'days': days, 'lanes': lanes,
        'params': params, 'dist': dist, 'cost': cost,
        'add_cost': add_cost, 'orders': orders, 'home_of': home_of,'lanes_check': lanes_check,
    }


# ---------------------------------------------------------------------------
# Construction Gloutonne d'une Tournée
# ---------------------------------------------------------------------------



def build_greedy_tour(data, week, driver, available_orders):
    HD       = data['home_of'][driver]
    min_rev  = data['params']['min_weekly_rev']
    dist     = data['dist']
    cost     = data['cost']
    lanes    = data['lanes']
    max_lane_per_day = data['params'].get('max_lane_per_day', 9)  # ceil(450/50)
    max_arc = data['params']['max_daily_dist'] 

    def remaining(m, c):
        return available_orders.get((m, c), 0) - tour_orders.count((m, c))

    tour_orders = []
    path        = [HD]
    total_rev   = 0.0
    total_dist  = 0.0
    total_dh    = 0.0
    current_loc = HD

    while True:
       # 1+2. Meilleure paire (scierie, client) atteignable et representable
        best_mill, best_cust, best_score = None, None, None
        for (m, c), qty in sorted(available_orders.items()):
            if remaining(m, c) <= 0:            continue
            if (current_loc, m) not in lanes:   continue
            if m in path or c in path:          continue
            dm = dist.get((current_loc, m))
            dc = dist.get((m, c))
            db = dist.get((c, HD))
            if dm is None or dc is None:        continue
            if dm > max_arc or dc > max_arc:    continue
            if db is None or db > max_arc:      continue
            score = dm
            if best_score is None or score < best_score:
                best_mill, best_cust, best_score = m, c, score
        if best_mill is None:
            break

        # 3. Ajoute aller-à-vide + livraison
        d_to_mill = dist.get((current_loc, best_mill), 0.0)
        d_deliver = dist.get((best_mill, best_cust), 0.0)
        path.extend([best_mill, best_cust])
        tour_orders.append((best_mill, best_cust))
        total_dist += d_to_mill + d_deliver
        total_dh   += d_to_mill                       # aller-à-vide = deadhead
        total_rev  += cost.get((best_mill, best_cust), 0.0)
        current_loc = best_cust

        # 4. Arrêt si revenu minimal atteint
        if total_rev >= min_rev:
            break

    # --- Fermeture au domicile ---
    if not tour_orders:
        return None
    if (current_loc, HD) not in lanes:
        return None  # dernier client sans retour possible : tournée rejetée
    d_back = dist.get((current_loc, HD), 0.0)
    path.append(HD)
    total_dist += d_back
    total_dh   += d_back

    # --- Règle warm-start : min_rev obligatoire (sinon c_min_weekly_revenue violée) ---
    if total_rev < min_rev:
        return None

    # --- Garde : tenir en 5 jours sous p_max_lane_per_day arcs/jour ---
    raw_arcs = [(path[i], path[i + 1]) for i in range(len(path) - 1)]
    if math.ceil(len(raw_arcs) / 5) > max_lane_per_day:
        return None  # tournée trop dense pour la semaine

    arcs = segment_arcs_by_day(raw_arcs)
    return {
        'driver':         driver,
        'path':           path,
        'arcs':           arcs,
        'total_dist':     total_dist,
        'deadhead_dist':  total_dh,
        'total_rev':      total_rev,
        'covered_orders': tour_orders,
    }


def segment_arcs_by_day(raw_arcs, n_days=5):
    n = len(raw_arcs)
    if n == 0:
        return []
    base, rem = divmod(n, n_days)
    per_day = [base + (1 if i < rem else 0) for i in range(n_days)]  # front-load
    arcs, idx = [], 0
    for day in range(1, n_days + 1):
        for _ in range(per_day[day - 1]):
            if idx >= n:
                break
            u, v = raw_arcs[idx]
            arcs.append((u, v, day))
            idx += 1
    return arcs

# ---------------------------------------------------------------------------
# Algorithme Principal (Séquentiel)
# ---------------------------------------------------------------------------

def run_heuristic(data):
    selected_tours_by_week = defaultdict(list)
    diagnostics = []

    for week in data['weeks']:
        print(f"\n--- Traitement Semaine {week} ---")
        
        # Filtre de l'inventaire pour la semaine courante
        available_orders = {
            (m, c): qty 
            for (m, c, w), qty in data['orders'].items() if w == week and qty > 0
        }
        
        assigned_tours = []
        
        for driver in data['drivers']:
            if len(assigned_tours) >= data['params']['fleet_size']:
                break # Flotte maximale atteinte
                
            tour = build_greedy_tour(data, week, driver, available_orders)
            
            if tour:
                assigned_tours.append(tour)
                # On retire immédiatement les commandes du pool disponible
                for m, c in tour['covered_orders']:
                    available_orders[(m, c)] -= 1
                    
        selected_tours_by_week[week] = assigned_tours
        print(f"  {len(assigned_tours)} chauffeurs engagés en mode glouton.")
        
        diagnostics.append({
            'week': week,
            'selected_tuple': assigned_tours
        })

    return selected_tours_by_week, diagnostics


# ---------------------------------------------------------------------------
# Construction des DataFrames pour AIMMS
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Construction des DataFrames pour AIMMS
# ---------------------------------------------------------------------------

def build_warm_dataframes(data, selected_tours_by_week):
    rows_D, rows_V, rows_Vd, rows_Vf = [], [], [], []
    rows_Beta, rows_Vis, rows_Pos, rows_X, rows_Alpha = [], [], [], [], []

    global_covered = Counter()

    for week, tours in selected_tours_by_week.items():
        
        # NOUVEAU : Compteur de tournées indépendant pour CHAQUE chauffeur
        driver_tour_count = Counter()
        
        for tour in tours:
            d = tour['driver']
            
            # Incrémente le compteur pour ce chauffeur spécifique
            driver_tour_count[d] += 1
            t_id = str(driver_tour_count[d]) # Sera '1' pour sa 1ère tournée, '2' pour la 2ème, etc.
            
            rows_D.append({'i_driver': d, 'i_weeks': week, 'p_initial_D': 1})
            rows_V.append({'i_tour': t_id, 'i_driver': d, 'i_weeks': week, 'p_initial_V': 1})
            
            working_days = set()
            positions = {}
            current_pos = 1
            
            for arc_idx, (loc1, loc2, day) in enumerate(tour['arcs']):
                working_days.add(day)
                
                rows_X.append({
                    'i_location1': loc1, 'i_location2': loc2,
                    'i_driver': d, 'i_day': str(day),
                    'i_weeks': week, 'i_tour': t_id,
                    'p_initial_X': 1,
                })
                
                if arc_idx == 0:
                    rows_Vd.append({'i_tour': t_id, 'i_driver': d, 'i_weeks': week, 'i_day': str(day), 'p_initial_Vd': 1})
                if arc_idx == len(tour['arcs']) - 1:
                    rows_Vf.append({'i_tour': t_id, 'i_driver': d, 'i_weeks': week, 'i_day': str(day), 'p_initial_Vf': 1})

                if loc1 not in positions:
                    positions[loc1] = current_pos
                    current_pos += 1
                if loc2 not in positions:
                    positions[loc2] = current_pos
                    current_pos += 1

            for day in working_days:
                rows_Beta.append({'i_driver': d, 'i_day': str(day), 'i_weeks': week, 'p_initial_Beta': 1})

            for loc, pos in positions.items():
                rows_Vis.append({'i_location': loc, 'i_driver': d, 'i_tour': t_id, 'i_weeks': week, 'p_initial_Vis': 1})
                rows_Pos.append({'i_location': loc, 'i_driver': d, 'i_tour': t_id, 'i_weeks': week, 'p_initial_Pos': pos})

            for m, c in tour['covered_orders']:
                global_covered[(m, c, week)] += 1

    for (mill, cust, week), qty in data['orders'].items():
        if qty > 0:
            alpha_val = qty - global_covered.get((mill, cust, week), 0)
            rows_Alpha.append({
                'i_mill': mill, 'i_customer': cust, 'i_weeks': week,
                'p_initial_Alpha': max(0, alpha_val),
            })

    return {
        'D': pd.DataFrame(rows_D), 'V': pd.DataFrame(rows_V),
        'Vd': pd.DataFrame(rows_Vd), 'Vf': pd.DataFrame(rows_Vf),
        'Beta': pd.DataFrame(rows_Beta), 'Vis': pd.DataFrame(rows_Vis),
        'Pos': pd.DataFrame(rows_Pos), 'X': pd.DataFrame(rows_X),
        'Alpha': pd.DataFrame(rows_Alpha),
    }, global_covered


# ---------------------------------------------------------------------------
# Écriture dans AIMMS & Diagnostic
# ---------------------------------------------------------------------------

def write_to_aimms(dfs):
    if not dfs['D'].empty:     my_aimms.p_initial_D.assign(dfs['D'])
    if not dfs['V'].empty:     my_aimms.p_initial_V.assign(dfs['V'])
    if not dfs['Vd'].empty:    my_aimms.p_initial_Vd.assign(dfs['Vd'])
    if not dfs['Vf'].empty:    my_aimms.p_initial_Vf.assign(dfs['Vf'])
    if not dfs['Beta'].empty:  my_aimms.p_initial_Beta.assign(dfs['Beta'])
    if not dfs['Vis'].empty:   my_aimms.p_initial_Vis.assign(dfs['Vis'])
    if not dfs['Pos'].empty:   my_aimms.p_initial_Pos.assign(dfs['Pos'])
    if not dfs['X'].empty:     my_aimms.p_initial_X.assign(dfs['X'])
    if not dfs['Alpha'].empty: my_aimms.p_initial_Alpha.assign(dfs['Alpha'])
    back = dict(my_aimms.p_initial_X.data())
    return {
        'ecrit':     len(dfs['X']),
        'relu':      len(back),
        'ech_ecrit': dfs['X'].iloc[0].to_dict() if not dfs['X'].empty else None,
        'ech_relu':  list(back.items())[:1],
        'ech_days':  list(my_aimms.s_Days.data())[:3],
    }

def print_diagnostic(data, diagnostics, global_covered,write_check):
    lines = []
    lines.append("=" * 65)
    lines.append("WARM-START : DIAGNOSTIC V3 (Greedy - Ultra Rapide)")
    lines.append("=" * 65)
    lc = data['lanes_check']
    lines.append(f"Lanes : reconstruit={lc['reconstruit']} | reel={lc['reel']} "
                 f"| hors domaine={lc['hors_domaine']}")
    lines.append(f"Echantillon s_Lanes : {lc['echantillon']}")
    
    total_ord = sum(q for q in data['orders'].values() if q > 0)
    total_cov = sum(global_covered.values())
    wc = write_check
    lines.append(f"p_initial_X : ecrit={wc['ecrit']} | relu={wc['relu']}")
    lines.append(f"  cle ecrite : {wc['ech_ecrit']}")
    lines.append(f"  cle relue  : {wc['ech_relu']}")
    lines.append(f"  s_Days     : {wc['ech_days']}")
    for diag in diagnostics:
        week = diag['week']
        tpl = diag['selected_tuple']
        lines.append(f"\n--- SEMAINE {week} ---")
        lines.append(f"  Chauffeurs engagés (V_D) : {len(tpl)}")
        
        if len(tpl) > 0:
            lines.append("\n  Détail des Tournées :")
            for t in tpl:
                drv = t['driver']
                home = data['home_of'][drv]
                j_debut = t['arcs'][0][2]
                j_fin   = t['arcs'][-1][2]
                path_str = " -> ".join(t['path'])
                lines.append(
                    f"    Driver: {drv} (HD={home})\n"
                    f"    Rev: {t['total_rev']:>6.0f}$ | Dist: {t['total_dist']:>5.0f}mi | Deadhead: {t['deadhead_dist']:>5.0f}mi | Jours: {j_debut} à {j_fin}\n"
                    f"    Parcours: {path_str}\n"
                )
            
    lines.append("\n" + "=" * 65)
    lines.append(f"BILAN GLOBAL DES COMMANDES")
    lines.append(f"Commandes totales (p_ord >= 1) : {total_ord}")
    lines.append(f"Commandes assignées flotte : {total_cov}")
    lines.append(f"Commandes Open Market (OM) : {total_ord - total_cov}")
    lines.append("=" * 65)

    output = "\n".join(lines)
    print(output)
    try:
        with open("warm_start_diagnostic.txt", "w", encoding="utf-8") as f:
            f.write(output)
    except Exception as exc:
        pass

def main():
    data = read_aimms_data()
    selected_tours_by_week, diagnostics = run_heuristic(data)
    dfs, global_covered = build_warm_dataframes(data, selected_tours_by_week)
    write_check = write_to_aimms(dfs)
    print_diagnostic(data, diagnostics, global_covered, write_check)

if __name__ == "__main__":
    main()