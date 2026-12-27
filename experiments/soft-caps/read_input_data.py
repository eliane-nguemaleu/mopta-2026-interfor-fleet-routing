# the AIMMS project is imported from the singleton module to ensure we instantiate it only once
from singleton import my_aimms
import pandas as pd

#  Import
input_file_path = "AIMMS-MOPTA Interfor data.xlsx"
input_data = pd.read_excel(input_file_path, sheet_name=None)
 
df_loc      = input_data["Locations_Edited"]
df_ship     = input_data["Order_Edited"]
df_carriers = input_data["Carriers"]
df_lanes    = input_data["Lanes_Edited"]

df_ship["Due Date"] = pd.to_datetime(df_ship["Due Date"])
df_ship["week"] = df_ship["Due Date"].dt.isocalendar()["week"].astype(str)

physical_mills     = set(df_ship["Origin"])
physical_customers = set(df_ship["Destination"])
physical_depots    = set(df_carriers["Carrier Home"])

#  identification unique des localisations 
def as_mill(city):     return f"{city}_mill"
def as_customer(city): return f"{city}_customer"
def as_depot(city):    return f"{city}_CH"

df_ship["Origin"]      = df_ship["Origin"].map(as_mill)
df_ship["Destination"] = df_ship["Destination"].map(as_customer)

df_carriers["Carrier Home"] = df_carriers["Carrier Home"].map(as_depot)
 
coords = df_loc.set_index("Location")[["Latitude","Longitude"]].to_dict("index")
rows = []
for city in physical_mills:     rows.append({"Location": as_mill(city),     **coords[city]})
for city in physical_customers: rows.append({"Location": as_customer(city), **coords[city]})
for city in physical_depots:    rows.append({"Location": as_depot(city),    **coords[city]})
df_loc = pd.DataFrame(rows)   # 225 lignes

new_lanes = []
for _, r in df_lanes.iterrows():
    o, d, mi, co = r["Origin"], r["Destination"], r["Mileage"], r["Cost"]
    if o in physical_mills and d in physical_customers:
        new_lanes.append((as_mill(o),     as_customer(d), mi, co))
    if o in physical_customers and d in physical_mills:
        new_lanes.append((as_customer(o), as_mill(d),     mi, co))
    if o in physical_customers and d in physical_depots:
        new_lanes.append((as_customer(o), as_depot(d),    mi, co))
    if o in physical_depots and d in physical_mills:
        new_lanes.append((as_depot(o),    as_mill(d),     mi, co))
df_lanes = pd.DataFrame(new_lanes, columns=["Origin","Destination","Mileage","Cost"])  # 11 264 lignes

#  Assignation AIMMS

all_locations = set(df_loc["Location"])
mills         = set(df_ship["Origin"])
customers     = set(df_ship["Destination"])
depots        = set(df_carriers["Carrier Home"])
drivers       = list(df_carriers["Carrier"].drop_duplicates())
weeks         = sorted(df_ship["week"].drop_duplicates().tolist())

my_aimms.s_Locations.assign(all_locations)
my_aimms.s_Mills.assign(mills)
my_aimms.s_Customers.assign(customers)
my_aimms.s_Drivers_Homes.assign(depots)
my_aimms.s_Drivers.assign(drivers)
my_aimms.s_Weeks.assign(weeks)



df_l_of_d = df_carriers[["Carrier", "Carrier Home"]].rename(
    columns={"Carrier": "i_driver", "Carrier Home": "p_l_of_d"}).reset_index(drop=True)
             
my_aimms.p_l_of_d.assign(df_l_of_d)


df_ord = (df_ship
          .groupby(["Origin", "Destination", "week"])
          .size()
          .reset_index(name="p_ord")
          .rename(columns={"Origin": "i_mill",
                           "Destination": "i_customer",
                           "week": "i_weeks"}))
my_aimms.p_ord.assign(df_ord)

# --- Numeros de commande individuels (s_Orders et parametres associes) ---
df_orders = df_ship[["Order Number", "Origin", "Destination", "week"]].copy()
df_orders["Order Number"] = df_orders["Order Number"].astype(str)

my_aimms.s_Orders.assign(df_orders["Order Number"].drop_duplicates().tolist())

my_aimms.p_order_mill.assign(
    df_orders[["Order Number", "Origin"]]
    .rename(columns={"Order Number": "i_order", "Origin": "p_order_mill"})
    .reset_index(drop=True)
)

my_aimms.p_order_customer.assign(
    df_orders[["Order Number", "Destination"]]
    .rename(columns={"Order Number": "i_order", "Destination": "p_order_customer"})
    .reset_index(drop=True)
)

my_aimms.p_order_week.assign(
    df_orders[["Order Number", "week"]]
    .rename(columns={"Order Number": "i_order", "week": "p_order_week"})
    .reset_index(drop=True)
)

df_add = (df_ship.groupby(["Origin", "Destination"])["Additional cost"]
          .first()                
          .reset_index()
          .rename(columns={"Origin": "i_mill",
                           "Destination": "i_customer",
                           "Additional cost": "p_additional_cost"}))
df_add = df_add[df_add["p_additional_cost"] > 0].reset_index(drop=True)
my_aimms.p_additional_cost.assign(df_add)




df_dist = df_lanes[["Origin", "Destination", "Mileage"]].rename(
    columns={"Origin": "i_location1", "Destination": "i_location2", "Mileage": "p_dist"}).reset_index(drop=True)
my_aimms.p_dist.assign(df_dist)

df_cost = df_lanes[["Origin", "Destination", "Cost"]].rename(
    columns={"Origin": "i_location1", "Destination": "i_location2", "Cost": "p_cost"}).reset_index(drop=True)
my_aimms.p_cost.assign(df_cost)

df_lat = (df_loc[["Location", "Latitude"]]
          .rename(columns={"Location": "i_location", "Latitude": "p_latitude"})
          .reset_index(drop=True))
my_aimms.p_latitude.assign(df_lat)
 
df_lon = (df_loc[["Location", "Longitude"]]
          .rename(columns={"Location": "i_location", "Longitude": "p_longitude"})
          .reset_index(drop=True))
my_aimms.p_longitude.assign(df_lon)



# ============================================================
# Vérifications post-chargement — écriture dans un fichier
# ============================================================
from pathlib import Path

diag_path = Path("diagnostic.txt")  # sera créé dans le dossier de travail AIMMS
lines = []
lines.append("=" * 60)
lines.append("DIAGNOSTIC: Données envoyées à AIMMS")
lines.append("=" * 60)
lines.append(f"Locations:        {len(all_locations)}")
lines.append(f"Mills:            {len(mills)}")
lines.append(f"Customers:        {len(customers)}")
lines.append(f"Drivers_Homes:    {len(depots)}")
lines.append(f"Drivers:          {len(drivers)}")
lines.append(f"Weeks:            {sorted(weeks)}")
lines.append(f"Lanes (total):    {len(df_lanes)}")

mc = df_lanes[df_lanes["Origin"].str.endswith("_mill") 
              & df_lanes["Destination"].str.endswith("_customer")]
cm = df_lanes[df_lanes["Origin"].str.endswith("_customer") 
              & df_lanes["Destination"].str.endswith("_mill")]
cd = df_lanes[df_lanes["Origin"].str.endswith("_customer") 
              & df_lanes["Destination"].str.endswith("_CH")]
dm = df_lanes[df_lanes["Origin"].str.endswith("_CH") 
              & df_lanes["Destination"].str.endswith("_mill")]

lines.append(f"  mill->customer:  {len(mc)}")
lines.append(f"  customer->mill:  {len(cm)}")
lines.append(f"  customer->home:  {len(cd)}")
lines.append(f"  home->mill:      {len(dm)}")

# Coûts et distances mill->customer
lines.append("")
lines.append(f"Cost mill->customer: min={mc['Cost'].min():.0f}, "
             f"median={mc['Cost'].median():.0f}, max={mc['Cost'].max():.0f}")
lines.append(f"Dist mill->customer: min={mc['Mileage'].min():.0f}, "
             f"median={mc['Mileage'].median():.0f}, max={mc['Mileage'].max():.0f}")

# Faisabilité par chauffeur (lanes home->mill avec dist <= 450)
p_max_daily = 450
p_max_final = 100
ordered_customers = set(df_ship["Destination"])
lines.append("")
lines.append(f"== Chauffeurs: lanes home->mill utilisables (dist <= {p_max_daily}) "
             f"et customers proches commandés (dist <= {p_max_final}) ==")
for _, driver_row in df_carriers.iterrows():
    driver_home = driver_row["Carrier Home"]
    dm_usable = dm[(dm["Origin"] == driver_home) & (dm["Mileage"] <= p_max_daily)]
    cd_usable = cd[(cd["Destination"] == driver_home) 
                   & (cd["Mileage"] <= p_max_final)
                   & (cd["Origin"].isin(ordered_customers))]
    lines.append(f"  {str(driver_row['Carrier']):20s} @ {driver_home:30s} : "
                 f"home->mill={len(dm_usable):3d}, customers<={p_max_final}mi={len(cd_usable):3d}")

diag_path.write_text("\n".join(lines), encoding="utf-8")