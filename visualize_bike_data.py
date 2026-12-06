import csv
import json
from collections import defaultdict
from math import asin, cos, radians, sin, sqrt
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import osmnx as ox
from matplotlib.collections import LineCollection
from matplotlib.lines import Line2D

STREETS_INPUT = Path("data/warszawa_siec_uliczna.graphml")
STATIONS_INPUT = Path("data/warszawa_stacje_metra.geojson")
INFRASTRUCTURE_INPUT = Path("data/warszawa_infrastruktura.geojson")
TRAFFIC_INPUT = Path("data/natezenie_ruchu_rowerowego_2026.csv")
CATEGORY_SUMMARY_OUTPUT = Path("data/podsumowanie_dlugosci_typami.csv")
COMBINED_MAP_OUTPUT = Path("data/warszawa_siec_i_infrastruktura.png")
EARTH_RADIUS_METERS = 6_371_008.8
INFRASTRUCTURE_COLOR = "#1677c8"
SCREENSHOT_REFERENCE_KM = {
    "ddr": 574.1,
    "cpr": 81.3,
    "pas": 52.7,
    "kontraruch": 165.3,
}
CATEGORY_LABELS = {
    "ddr": "Drogi dla rowerów",
    "cpr": "Ciągi pieszo-rowerowe",
    "pas": "Pasy rowerowe",
    "kontraruch": "Ulice z kontraruchem",
    "kontrapas": "Kontrapasy",
    "inny": "Inne",
}


def parse_coordinate(value: object) -> tuple[float, float]:
    longitude, latitude = value[0], value[1]
    return float(longitude), float(latitude)


def distance_meters(
    first: tuple[float, float], second: tuple[float, float]
) -> float:
    longitude_1, latitude_1 = map(radians, first)
    longitude_2, latitude_2 = map(radians, second)
    latitude_difference = latitude_2 - latitude_1
    longitude_difference = longitude_2 - longitude_1
    haversine = (
        sin(latitude_difference / 2) ** 2
        + cos(latitude_1)
        * cos(latitude_2)
        * sin(longitude_difference / 2) ** 2
    )
    return 2 * EARTH_RADIUS_METERS * asin(sqrt(haversine))


def calculate_feature_lengths(
    data: dict[str, Any],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for raw_feature in data["features"]:
        geometry = raw_feature["geometry"]
        coordinates = geometry["coordinates"]
        parts = [coordinates] if geometry["type"] == "LineString" else coordinates
        length_meters = sum(
            distance_meters(parse_coordinate(first), parse_coordinate(second))
            for part in parts
            for first, second in zip(part, part[1:])
        )
        properties = raw_feature.get("properties") or {}
        source_length_value = properties.get("DLUGOSC")
        try:
            source_length = float(source_length_value)
        except (TypeError, ValueError):
            source_length = None

        rows.append(
            {
                "source_category": str(properties.get("TYP_TRASY") or "nieznany"),
                "source_length_m": source_length,
                "haversine_length_m": length_meters,
            }
        )
    return rows


def summarize_categories(
    rows: list[dict[str, object]],
) -> list[dict[str, object]]:
    totals: dict[str, dict[str, float | int]] = defaultdict(
        lambda: {
            "feature_count": 0,
            "source_length_m": 0.0,
            "haversine_length_m": 0.0,
        }
    )
    for row in rows:
        category = str(row["source_category"])
        totals[category]["feature_count"] += 1
        totals[category]["haversine_length_m"] += float(
            row["haversine_length_m"]
        )
        if row["source_length_m"] is not None:
            totals[category]["source_length_m"] += float(row["source_length_m"])

    summary_rows: list[dict[str, object]] = []
    for category, category_totals in sorted(
        totals.items(),
        key=lambda item: CATEGORY_LABELS.get(item[0], item[0]),
    ):
        source_length_km = float(category_totals["source_length_m"]) / 1000
        haversine_length_km = float(category_totals["haversine_length_m"]) / 1000
        reference_km = SCREENSHOT_REFERENCE_KM.get(category)
        summary_rows.append(
            {
                "source_category": category,
                "category": CATEGORY_LABELS.get(category, f"Inne ({category})"),
                "feature_count": category_totals["feature_count"],
                "source_length_km": round(source_length_km, 3),
                "haversine_length_km": round(haversine_length_km, 3),
                "reference_end_2025_km": reference_km,
                "source_minus_reference_km": (
                    round(source_length_km - reference_km, 3)
                    if reference_km is not None
                    else None
                ),
                "haversine_minus_reference_km": (
                    round(haversine_length_km - reference_km, 3)
                    if reference_km is not None
                    else None
                ),
            }
        )
    return summary_rows


def write_category_summary(
    rows: list[dict[str, object]],
    output_path: Path = CATEGORY_SUMMARY_OUTPUT,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = (
        "source_category",
        "category",
        "feature_count",
        "source_length_km",
        "haversine_length_km",
        "reference_end_2025_km",
        "source_minus_reference_km",
        "haversine_minus_reference_km",
    )
    with output_path.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def read_traffic_measurements(
    input_path: Path = TRAFFIC_INPUT,
) -> list[dict[str, object]]:
    with input_path.open(encoding="utf-8", newline="") as input_file:
        measurements: list[dict[str, object]] = []
        for row in csv.DictReader(input_file):
            measurements.append(
                {
                    "name": row["name"],
                    "latitude": float(row["latitude"]),
                    "longitude": float(row["longitude"]),
                    "estimated_daily_traffic": int(
                        row["estimated_daily_traffic"]
                    ),
                }
            )
    if not measurements:
        raise ValueError(f"Brak punktów pomiarowych w pliku {input_path}.")
    return measurements


def draw_combined_map(
    infrastructure: dict[str, Any],
    streets_path: Path = STREETS_INPUT,
    stations_path: Path = STATIONS_INPUT,
    traffic_path: Path = TRAFFIC_INPUT,
    output_path: Path = COMBINED_MAP_OUTPUT,
) -> None:

    graph = ox.load_graphml(streets_path)
    station_data = json.loads(stations_path.read_text(encoding="utf-8"))
    stations = station_data.get("features")
    traffic_measurements = read_traffic_measurements(traffic_path)

    figure, axis = ox.plot_graph(
        graph,
        figsize=(14, 14),
        bgcolor="white",
        node_size=0,
        edge_color="#aeb8c2",
        edge_linewidth=0.35,
        show=False,
        close=False,
    )
    infrastructure_lines: list[list[tuple[float, float]]] = []
    for feature in infrastructure["features"]:
        geometry = feature["geometry"]
        parts = (
            [geometry["coordinates"]]
            if geometry["type"] == "LineString"
            else geometry["coordinates"]
        )
        for part in parts:
            line = [(float(point[0]), float(point[1])) for point in part]
            if len(line) >= 2:
                infrastructure_lines.append(line)

    axis.add_collection(
        LineCollection(
            infrastructure_lines,
            colors=INFRASTRUCTURE_COLOR,
            linewidths=1.1,
            alpha=0.95,
            zorder=2,
        )
    )
    station_coordinates = [
        feature["geometry"]["coordinates"]
        for feature in stations
        if feature.get("geometry", {}).get("type") == "Point"
    ]
    axis.scatter(
        [coordinate[0] for coordinate in station_coordinates],
        [coordinate[1] for coordinate in station_coordinates],
        color="#111111",
        edgecolors="white",
        linewidths=0.7,
        s=24,
        zorder=3,
    )
    traffic_counts = [
        int(measurement["estimated_daily_traffic"])
        for measurement in traffic_measurements
    ]
    traffic_points = axis.scatter(
        [
            float(measurement["longitude"])
            for measurement in traffic_measurements
        ],
        [
            float(measurement["latitude"])
            for measurement in traffic_measurements
        ],
        c=traffic_counts,
        cmap="YlOrRd",
        s=38,
        edgecolors="#222222",
        linewidths=0.45,
        alpha=0.9,
        zorder=4,
    )
    figure.colorbar(
        traffic_points,
        ax=axis,
        label="Szacunkowe dobowe natężenie ruchu [rowerzyści/dobę]",
        shrink=0.72,
    )
    axis.legend(
        handles=[
            Line2D(
                [0],
                [0],
                color="#aeb8c2",
                linewidth=1.5,
                label="Publiczna sieć drogowa OSM",
            ),
            Line2D(
                [0],
                [0],
                color=INFRASTRUCTURE_COLOR,
                linewidth=2,
                label="Infrastruktura rowerowa ZDM",
            ),
            Line2D(
                [0],
                [0],
                marker="o",
                color="none",
                markerfacecolor="#111111",
                markeredgecolor="white",
                markersize=7,
                label="Stacje metra",
            ),
            Line2D(
                [0],
                [0],
                marker="o",
                color="none",
                markerfacecolor="#f28e2b",
                markeredgecolor="#222222",
                markersize=7,
                label="Przekroje pomiarowe ZDM 2026",
            ),
        ],
        loc="lower left",
        frameon=True,
    )
    axis.set_title(
        "Ulice OSM, infrastruktura ZDM, stacje metra i natężenie ruchu rowerowego"
    )
    figure.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=220, bbox_inches="tight")
    plt.close(figure)
    print(f"Mapa łączona: {output_path}")


def main() -> None:
    infrastructure = json.loads(
        INFRASTRUCTURE_INPUT.read_text(encoding="utf-8")
    )
    lengths = calculate_feature_lengths(infrastructure)
    category_summary = summarize_categories(lengths)
    write_category_summary(category_summary)
    total_haversine_km = sum(
        float(row["haversine_length_m"]) for row in lengths
    ) / 1000
    total_source_km = sum(
        float(row["source_length_m"])
        for row in lengths
        if row["source_length_m"] is not None
    ) / 1000
    print(f"Liczba odcinków ZDM: {len(lengths)}")
    print(f"Łączna długość haversine: {total_haversine_km:.3f} km")
    print(f"Łączna długość wg pola DLUGOSC: {total_source_km:.3f} km")
    print(f"Podsumowanie długości według typów: {CATEGORY_SUMMARY_OUTPUT}")

    draw_combined_map(infrastructure)



if __name__ == "__main__":
    main()
