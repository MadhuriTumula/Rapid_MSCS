"""Map of synthetic households.

Block-group color shows how many synthetic households were allocated there.
Points distinguish households placed on a residential footprint from households
placed in the study-area intersection because no residential footprint was
available. Neither layer is an observed customer.
"""

from pathlib import Path

import folium
import geopandas as gpd
import pandas as pd
from folium.plugins import FastMarkerCluster
from shapely.geometry import mapping
from shapely.geometry.base import BaseGeometry


def write_demand_map(
    households: pd.DataFrame,
    block_groups: gpd.GeoDataFrame,
    stores: gpd.GeoDataFrame,
    study: BaseGeometry,
    destination: Path,
) -> None:
    """Write the household distribution map."""
    centroid = study.centroid
    canvas = folium.Map(location=[centroid.y, centroid.x], zoom_start=13, tiles="OpenStreetMap")
    counts = households.groupby(households["block_group"].astype(str)).size()
    areas = block_groups[["block_group_geoid", "geometry"]].copy()
    areas["block_group_geoid"] = areas["block_group_geoid"].astype(str)
    areas["households"] = areas["block_group_geoid"].map(counts).fillna(0)
    folium.Choropleth(
        geo_data=areas.to_json(),
        data=areas,
        columns=["block_group_geoid", "households"],
        key_on="feature.properties.block_group_geoid",
        fill_color="YlGnBu",
        fill_opacity=0.55,
        line_opacity=0.4,
        legend_name="Synthetic households by block group",
        name="Block groups",
    ).add_to(canvas)
    folium.GeoJson(
        mapping(study),
        name="Study area",
        style_function=lambda _feature: {"color": "#111111", "weight": 2, "fillOpacity": 0},
    ).add_to(canvas)
    _cluster(
        canvas,
        households[households["placement_method"] == "residential_building"],
        "Households on residential buildings",
    )
    _cluster(
        canvas,
        households[households["placement_method"] != "residential_building"],
        "Households without a residential footprint",
    )
    if not stores.empty and "latitude" in stores.columns:
        for _, store in stores.iterrows():
            folium.CircleMarker(
                location=[float(store["latitude"]), float(store["longitude"])],
                radius=6,
                color="#7b241c",
                fill=True,
                tooltip=str(store.get("name") or store.get("store_id")),
            ).add_to(canvas)
    folium.LayerControl().add_to(canvas)
    _legend(
        canvas,
        "Synthetic households scaled from ACS household totals by the share of each "
        "block group inside the study area. These are not observed customers. "
        "Income and vehicle attributes are not shown as demand.",
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(destination)


def _cluster(canvas, frame: pd.DataFrame, name: str) -> None:
    if frame.empty:
        return
    locations = frame[["latitude", "longitude"]].astype(float).values.tolist()
    FastMarkerCluster(locations, name=name).add_to(canvas)


def _legend(canvas, text: str) -> None:
    escaped = text.replace("&", "&amp;").replace("<", "&lt;")
    canvas.get_root().html.add_child(
        folium.Element(
            "<div style='position:fixed;bottom:24px;left:24px;z-index:9999;"
            "background:white;padding:8px 12px;border:1px solid #ccc;max-width:420px;"
            f"font-size:13px'>{escaped}</div>"
        )
    )
