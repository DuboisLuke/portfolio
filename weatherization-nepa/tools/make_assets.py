"""Join mart to TIGER tract geometry, name places, render story assets.

Reads data/mart_tract_priority.csv (exported from the dbt mart) and the
raw TIGER zips. Writes story-assets/*.png, results.json, and the card
image. All numbers on the story page come from results.json.
"""
import json
import os

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
ASSETS = os.path.join(ROOT, "story-assets")
COUNTIES = ["42069", "42079", "42089", "42115", "42131", "42127"]
NAMES = {"42069": "Lackawanna", "42079": "Luzerne", "42089": "Monroe",
         "42115": "Susquehanna", "42131": "Wyoming", "42127": "Wayne"}

FOREST, CREAM, ACCENT, INK = "#1e3a2f", "#f7f4ec", "#c98a3d", "#22302a"
HEAT = LinearSegmentedColormap.from_list(
    "heat", ["#f7f4ec", "#ecd9ae", "#d99a4e", "#b3542e", "#6e2a1e"])
COOL = LinearSegmentedColormap.from_list(
    "cool", ["#f7f4ec", "#cfe0d2", "#7fa58c", "#2c5240", "#1e3a2f"])
plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": INK,
                     "axes.edgecolor": "#d8d0bd", "axes.labelcolor": INK,
                     "xtick.color": INK, "ytick.color": INK})


def load():
    mart = pd.read_csv(os.path.join(ROOT, "data", "mart_tract_priority.csv"),
                       dtype={"tract_geoid": str, "county_geoid": str})
    tracts = gpd.read_file(f"zip://{ROOT}/data/raw/tl_2024_42_tract.zip")
    tracts = tracts[tracts.COUNTYFP.isin([c[2:] for c in COUNTIES])].copy()
    g = tracts.merge(mart, left_on="GEOID", right_on="tract_geoid", how="left")
    places = gpd.read_file(f"zip://{ROOT}/data/raw/tl_2024_42_place.zip")
    # Name each tract by the incorporated place / CDP covering its centroid.
    cent = g.copy()
    cent["geometry"] = cent.geometry.representative_point()
    joined = gpd.sjoin(cent[["tract_geoid", "geometry"]],
                       places[["NAME", "NAMELSAD", "geometry"]],
                       how="left", predicate="within")
    joined = joined.drop_duplicates("tract_geoid").set_index("tract_geoid")
    g["place_name"] = g.tract_geoid.map(joined.NAME)
    g["place_label"] = g.tract_geoid.map(joined.NAMELSAD)
    return g


def county_lines(ax, g):
    counties = g.dissolve(by="county_geoid")
    counties.boundary.plot(ax=ax, color=FOREST, linewidth=1.1)
    for _, row in counties.iterrows():
        pt = row.geometry.representative_point()
        ax.annotate(NAMES[row.name], (pt.x, pt.y), ha="center", fontsize=10,
                    fontweight="bold", color=FOREST,
                    bbox=dict(boxstyle="round,pad=0.25", fc=CREAM, ec="none", alpha=0.75))


def choropleth(g, column, title, label, fname, cmap=HEAT, vmin=None, vmax=None):
    fig, ax = plt.subplots(figsize=(10, 7.2))
    fig.patch.set_facecolor(CREAM)
    ax.set_facecolor(CREAM)
    g.plot(column=column, ax=ax, cmap=cmap, linewidth=0.25,
           edgecolor="#ffffff", vmin=vmin, vmax=vmax,
           missing_kwds={"color": "#cccccc", "label": "No LEAD estimate"},
           legend=True, legend_kwds={"label": label, "shrink": 0.75})
    county_lines(ax, g)
    ax.set_title(title, fontsize=15, fontweight="bold", color=FOREST, loc="left")
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS, fname), dpi=170, facecolor=CREAM)
    plt.close(fig)
    print("wrote", fname)


def main():
    os.makedirs(ASSETS, exist_ok=True)
    g = load()
    m = pd.DataFrame(g.drop(columns="geometry"))

    choropleth(g, "eligible_energy_burden_pct",
               "Energy burden for weatherization-eligible households",
               "Energy cost as % of income (LEAD, at or below 200% FPL)",
               "map-energy-burden.png", vmin=4, vmax=22)
    choropleth(g, "priority_score",
               "Weatherization priority score by census tract",
               "Priority score, 0 to 100 (weights shown in methods)",
               "map-priority-score.png", cmap=COOL, vmin=15, vmax=90)
    choropleth(g, "pct_expensive_heat",
               "Homes heated with oil, propane, or electricity",
               "Share of occupied homes (ACS 2024)",
               "map-expensive-heat.png", vmin=0, vmax=100)
    choropleth(g, "pct_built_pre_1960",
               "Homes built before 1960",
               "Share of housing units (ACS 2024)",
               "map-pre1960.png", cmap=COOL, vmin=0, vmax=90)

    # Burden by income bracket, from the raw LEAD extract.
    lead = pd.read_csv(os.path.join(ROOT, "data", "raw", "lead_fpl_tracts_nepa.csv"),
                       usecols=["FPL150", "UNITS", "HINCP*UNITS", "ELEP*UNITS",
                                "GASP*UNITS", "FULP*UNITS"])
    lead["cost"] = lead["ELEP*UNITS"] + lead["GASP*UNITS"] + lead["FULP*UNITS"]
    order = ["0-100%", "100-150%", "150-200%", "200-400%", "400%+"]
    by_fpl = lead.groupby("FPL150").apply(
        lambda d: pd.Series({
            "households": d.UNITS.sum(),
            "avg_income": d["HINCP*UNITS"].sum() / d.UNITS.sum(),
            "avg_cost": d.cost.sum() / d.UNITS.sum(),
            "burden_pct": 100 * d.cost.sum() / d["HINCP*UNITS"].sum()}),
        include_groups=False).reindex(order)

    fig, ax = plt.subplots(figsize=(9, 4.6))
    fig.patch.set_facecolor(CREAM)
    ax.set_facecolor(CREAM)
    colors = ["#6e2a1e", "#b3542e", "#d99a4e", "#7fa58c", "#2c5240"]
    bars = ax.bar(order, by_fpl.burden_pct, color=colors)
    for b, v in zip(bars, by_fpl.burden_pct):
        ax.annotate(f"{v:.1f}%", (b.get_x() + b.get_width() / 2, v),
                    ha="center", va="bottom", fontweight="bold")
    ax.set_xlabel("Household income as percent of the federal poverty line")
    ax.set_ylabel("Energy cost as % of income")
    ax.set_title("The poorest households pay the largest share for energy",
                 fontsize=14, fontweight="bold", color=FOREST, loc="left")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS, "chart-burden-by-income.png"), dpi=170, facecolor=CREAM)
    plt.close(fig)

    # Scatter: burden vs expensive heat, sized by eligible households.
    fig, ax = plt.subplots(figsize=(9, 5.2))
    fig.patch.set_facecolor(CREAM)
    ax.set_facecolor(CREAM)
    palette = {"Lackawanna": "#1e3a2f", "Luzerne": "#b3542e", "Monroe": "#c98a3d",
               "Susquehanna": "#5a7a5e", "Wyoming": "#7a5a8c", "Wayne": "#3d6e8c"}
    for county, d in m.dropna(subset=["eligible_energy_burden_pct"]).groupby("county_name"):
        ax.scatter(d.pct_expensive_heat, d.eligible_energy_burden_pct,
                   s=18 + d.lead_households_eligible / 12, alpha=0.65,
                   color=palette[county], label=county, edgecolor="white", linewidth=0.4)
    ax.set_xlabel("Share of homes heated with oil, propane, or electricity (%)")
    ax.set_ylabel("Eligible-household energy burden (%)")
    ax.set_title("Burden tracks heating fuel more than housing age",
                 fontsize=14, fontweight="bold", color=FOREST, loc="left")
    ax.legend(frameon=False, ncol=3, fontsize=9, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS, "chart-burden-vs-fuel.png"), dpi=170, facecolor=CREAM)
    plt.close(fig)

    # Card image: priority map, tighter crop.
    fig, ax = plt.subplots(figsize=(8, 5))
    fig.patch.set_facecolor(CREAM)
    ax.set_facecolor(CREAM)
    g.plot(column="priority_score", ax=ax, cmap=COOL, linewidth=0.25,
           edgecolor="#ffffff", vmin=15, vmax=90,
           missing_kwds={"color": "#cccccc"})
    county_lines(ax, g)
    ax.axis("off")
    fig.tight_layout(pad=0.2)
    fig.savefig(os.path.join(ASSETS, "card-weatherization.jpg"), dpi=170, facecolor=CREAM)
    plt.close(fig)

    m["place_label"] = m.place_label.fillna(m.county_name + " County (no place at tract center)")
    top = m.nsmallest(15, "priority_rank")
    results = {
        "tracts": int(len(m)),
        "population": int(m.population.sum()),
        "eligible_households": int(round(m.lead_households_eligible.sum())),
        "below_poverty_households": int(round(m.lead_households_below_poverty.sum())),
        "median_burden_eligible": round(float(m.eligible_energy_burden_pct.median()), 1),
        "p90_burden_eligible": round(float(m.eligible_energy_burden_pct.quantile(0.9)), 1),
        "median_burden_all": round(float(m.all_household_energy_burden_pct.median()), 1),
        "median_burden_below_poverty": round(float(m.below_poverty_energy_burden_pct.median()), 1),
        "tracts_no_lead_estimate": int(m.eligible_energy_burden_pct.isna().sum()),
        "by_fpl": {k: {kk: round(float(vv), 1) for kk, vv in v.items()}
                   for k, v in by_fpl.iterrows()},
        "counties": m.groupby("county_name").agg(
            tracts=("tract_geoid", "count"), population=("population", "sum"),
            eligible_households=("lead_households_eligible", "sum"),
            median_burden=("eligible_energy_burden_pct", "median"),
            top25=("priority_rank", lambda s: int((s <= 25).sum())),
        ).round(1).reset_index().to_dict("records"),
        "top15": top[["priority_rank", "tract_geoid", "county_name", "place_label",
                      "priority_score", "eligible_energy_burden_pct",
                      "pct_built_pre_1960", "pct_expensive_heat", "pct_renter",
                      "lead_households_eligible", "population",
                      "median_household_income"]].round(1).to_dict("records"),
        "top25_eligible_share_pct": round(100 * float(
            m[m.priority_rank <= 25].lead_households_eligible.sum()
            / m.lead_households_eligible.sum()), 1),
        "corr_burden_expensive_heat": round(float(
            m[["eligible_energy_burden_pct", "pct_expensive_heat"]].corr().iloc[0, 1]), 2),
        "corr_burden_pre1960": round(float(
            m[["eligible_energy_burden_pct", "pct_built_pre_1960"]].corr().iloc[0, 1]), 2),
    }
    with open(os.path.join(ROOT, "results.json"), "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
