"""Maps and charts for Paid to Flood Again."""
import json
import os

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.colors import ListedColormap

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
ASSETS = os.path.join(ROOT, "story-assets")
FOREST = "#1e4634"
CREAM = "#f7f3ea"


def choropleth(df, col, title, fname, cmap="YlOrBr", legend_label=""):
    fig, ax = plt.subplots(figsize=(9, 7))
    fig.patch.set_facecolor(CREAM)
    ax.set_facecolor(CREAM)
    df.plot(column=col, ax=ax, cmap=cmap, linewidth=0.25,
            edgecolor="#8a8378", legend=True,
            legend_kwds={"label": legend_label, "shrink": 0.7})
    df.dissolve(by="county").boundary.plot(ax=ax, color=FOREST, linewidth=1.2)
    ax.set_title(title, fontsize=13, color=FOREST, loc="left")
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS, fname), dpi=160,
                facecolor=fig.get_facecolor())
    plt.close(fig)
    print(fname)


def main():
    os.makedirs(ASSETS, exist_ok=True)
    df = gpd.read_parquet(os.path.join(ROOT, "data",
                                       "mart_tract_priority.parquet"))
    results = json.load(open(os.path.join(ROOT, "results.json")))
    choropleth(df, "priority_score",
               "Mitigation priority score by census tract",
               "map-priority-score.png", cmap="YlOrRd",
               legend_label="Priority score (0 to 100)")
    choropleth(df, "payout_per_unit",
               "NFIP paid claims per housing unit, 1978 to 2026",
               "map-payout-per-unit.png", cmap="Blues",
               legend_label="Dollars paid per housing unit")
    df["sfha_pct"] = df["sfha_land_share"] * 100
    choropleth(df, "sfha_pct",
               "Share of tract land in the Special Flood Hazard Area",
               "map-sfha-share.png", cmap="PuBuGn",
               legend_label="Percent of tract land")
    arch_colors = {
        "Buyout screening": "#8c2d1b",
        "Elevation screening": "#1e6f8e",
        "Floodproofing screening": "#4a9e7f",
        "Drainage and stormwater screening": "#e0a458",
        "Insurance and outreach screening": "#b8b0a0",
    }
    df["arch_color"] = df["mitigation_archetype"].map(arch_colors)
    fig, ax = plt.subplots(figsize=(9, 7))
    fig.patch.set_facecolor(CREAM)
    ax.set_facecolor(CREAM)
    df.plot(color=df["arch_color"], ax=ax, linewidth=0.25, edgecolor="#8a8378")
    df.dissolve(by="county").boundary.plot(ax=ax, color=FOREST, linewidth=1.2)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c)
               for c in arch_colors.values()]
    ax.legend(handles, list(arch_colors.keys()), loc="lower left",
              fontsize=8, framealpha=0.95)
    ax.set_title("First mitigation screen by census tract", fontsize=13,
                 color=FOREST, loc="left")
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS, "map-archetypes.png"), dpi=160,
                facecolor=fig.get_facecolor())
    plt.close(fig)
    print("map-archetypes.png")

    decade = pd.DataFrame(results["by_decade"])
    fig, ax = plt.subplots(figsize=(9, 4.2))
    fig.patch.set_facecolor(CREAM)
    ax.set_facecolor(CREAM)
    ax.bar(decade["decade"].astype(str), decade["payout"] / 1e6,
           color=FOREST)
    ax.set_ylabel("Paid claims, millions of dollars")
    ax.set_xlabel("Decade of loss (2020s is partial, through 2026)")
    ax.set_title("Paid flood claims by decade, three counties",
                 color=FOREST, loc="left")
    for _, r in decade.iterrows():
        ax.text(str(int(r["decade"])), r["payout"] / 1e6 + 1,
                f"${r['payout']/1e6:.0f}M", ha="center", fontsize=9)
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS, "chart-payout-by-decade.png"), dpi=160,
                facecolor=fig.get_facecolor())
    plt.close(fig)
    print("chart-payout-by-decade.png")

    # card image: priority map cropped square-ish
    fig, ax = plt.subplots(figsize=(8, 5))
    fig.patch.set_facecolor(CREAM)
    ax.set_facecolor(CREAM)
    df.plot(column="priority_score", ax=ax, cmap="YlOrRd", linewidth=0.2,
            edgecolor="#8a8378")
    df.dissolve(by="county").boundary.plot(ax=ax, color=FOREST, linewidth=1)
    ax.axis("off")
    fig.tight_layout(pad=0.2)
    fig.savefig(os.path.join(ASSETS, "card-flood-mitigation.jpg"), dpi=160,
                facecolor=fig.get_facecolor())
    plt.close(fig)
    print("card-flood-mitigation.jpg")


if __name__ == "__main__":
    main()
