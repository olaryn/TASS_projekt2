import ast
import csv
import xml.etree.ElementTree as ET
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import shapely

from graph_search import candidate_gaps, gap_edges, grow_from_components

STREETS_INPUT = Path("data/warszawa_siec_uliczna.graphml")
INFRASTRUCTURE_INPUT = Path("data/warszawa_infrastruktura.geojson")
NETWORK_OUTPUT = Path("data/siec_rowerowa.gpkg")
MATCHING_OUTPUT = Path("data/dopasowanie_zdm_osm.csv")
COMPONENTS_OUTPUT = Path("data/skladowe_infrastruktury.csv")
GRAPHML_NS = "{http://graphml.graphdrawing.org/xmlns}"
METRIC_CRS = "EPSG:2180"
SAMPLE_STEP_METERS = 5.0
MATCH_DISTANCE_METERS = 15.0
SENSITIVITY_DISTANCES = (10.0, 15.0, 20.0, 30.0)
MIN_COVERAGE = 0.5
MAX_LINK_METERS = 30.0
CANDIDATE_TYPES = {
    "primary",
    "primary_link",
    "secondary",
    "secondary_link",
    "tertiary",
    "tertiary_link",
    "unclassified",
    "residential",
    "living_street",
    "pedestrian",
    "cycleway",
    "road",
}


def highway_types(value: str | None) -> set[str]:
    if not value:
        return set()
    if value.startswith("["):
        return set(ast.literal_eval(value))
    return {value}


def read_streets(
    path: Path = STREETS_INPUT,
) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    keys: dict[str, str] = {}
    nodes: dict[str, tuple[float, float]] = {}
    edges: dict[tuple[str, str, int], dict[str, object]] = {}

    for _, element in ET.iterparse(path, events=("end",)):
        tag = element.tag.removeprefix(GRAPHML_NS)
        if tag == "key":
            keys[element.get("id")] = element.get("attr.name")
            continue
        if tag not in ("node", "edge"):
            continue

        data = {keys[item.get("key")]: item.text for item in element}
        if tag == "node":
            nodes[element.get("id")] = (float(data["x"]), float(data["y"]))
        else:
            source, target = element.get("source"), element.get("target")
            u, v = sorted((source, target))
            length = float(data["length"])
            key = (u, v, round(length))
            if key not in edges:
                edges[key] = {
                    "u": u,
                    "v": v,
                    "highway": data.get("highway"),
                    "name": data.get("name"),
                    "geometry": data.get("geometry")
                    or f"LINESTRING ({nodes[source][0]} {nodes[source][1]}, "
                    f"{nodes[target][0]} {nodes[target][1]})",
                }
        element.clear()

    frame = pd.DataFrame(edges.values())
    geometry = shapely.from_wkt(frame.pop("geometry").to_numpy())
    edge_frame = gpd.GeoDataFrame(frame, geometry=geometry, crs="EPSG:4326")
    node_frame = gpd.GeoDataFrame(
        {"node": list(nodes)},
        geometry=shapely.points(list(nodes.values())),
        crs="EPSG:4326",
    )
    return edge_frame.to_crs(METRIC_CRS), node_frame.to_crs(METRIC_CRS)


def sample_lines(
    geometries: np.ndarray, step: float = SAMPLE_STEP_METERS
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    lengths = shapely.length(geometries)
    counts = np.maximum(np.ceil(lengths / step).astype(int), 1)
    line_index = np.repeat(np.arange(len(geometries)), counts)
    starts = np.repeat(np.cumsum(counts) - counts, counts)
    fractions = (np.arange(counts.sum()) - starts + 0.5) / np.repeat(counts, counts)
    points = shapely.line_interpolate_point(
        geometries[line_index], fractions, normalized=True
    )
    weights = (lengths / counts)[line_index]
    return line_index, points, weights


def match_infrastructure(
    edges: gpd.GeoDataFrame, infrastructure: gpd.GeoDataFrame
) -> tuple[pd.DataFrame, list[dict[str, float]]]:
    _, points, weights = sample_lines(infrastructure.geometry.explode().to_numpy())
    tree = shapely.STRtree(edges.geometry.to_numpy())
    (point_index, edge_index), distances = tree.query_nearest(
        points,
        max_distance=max(SENSITIVITY_DISTANCES),
        return_distance=True,
        all_matches=False,
    )
    edge_lengths = edges.geometry.length.to_numpy()
    total_km = weights.sum() / 1000

    coverage: dict[float, np.ndarray] = {}
    statistics: list[dict[str, float]] = []
    for distance in SENSITIVITY_DISTANCES:
        close = distances <= distance
        assigned = np.bincount(
            edge_index[close],
            weights=weights[point_index[close]],
            minlength=len(edges),
        )
        coverage[distance] = np.minimum(assigned / edge_lengths, 1.0)
        matched = coverage[distance] >= MIN_COVERAGE
        statistics.append(
            {
                "distance_m": distance,
                "zdm_km": round(total_km, 3),
                "zdm_assigned_km": round(weights[point_index[close]].sum() / 1000, 3),
                "zdm_assigned_share": round(
                    weights[point_index[close]].sum() / 1000 / total_km, 4
                ),
                "osm_matched_edges": int(matched.sum()),
                "osm_matched_km": round(edge_lengths[matched].sum() / 1000, 3),
            }
        )

    columns = {f"coverage_{int(distance)}": values for distance, values in coverage.items()}
    return pd.DataFrame(columns, index=edges.index), statistics


def build_network(edges: gpd.GeoDataFrame) -> tuple[nx.Graph, gpd.GeoDataFrame]:
    candidate = edges["highway"].map(lambda value: bool(highway_types(value) & CANDIDATE_TYPES))
    kept = edges[edges["infra"] | candidate].copy()
    kept["length"] = kept.geometry.length
    kept = kept.sort_values(["infra", "length"], ascending=[False, True])
    kept = kept.drop_duplicates(["u", "v"])

    graph = nx.from_pandas_edgelist(kept, "u", "v", edge_attr=["length", "infra"])
    largest = max(nx.connected_components(graph), key=len)
    kept = kept[kept["u"].isin(largest) & kept["v"].isin(largest)]
    return graph.subgraph(largest).copy(), kept


def label_components(
    graph: nx.Graph, edges: gpd.GeoDataFrame, attribute: str
) -> pd.DataFrame:
    bike_graph = graph.edge_subgraph(
        (u, v) for u, v, value in graph.edges(data=attribute) if value
    )
    components = sorted(
        nx.connected_components(bike_graph),
        key=lambda nodes: bike_graph.subgraph(nodes).size(weight="length"),
        reverse=True,
    )
    node_component = {
        node: number for number, nodes in enumerate(components) for node in nodes
    }
    edges["component"] = np.where(
        edges[attribute], edges["u"].map(node_component).fillna(-1), -1
    ).astype(int)
    nx.set_node_attributes(graph, -1, "component")
    nx.set_node_attributes(graph, node_component, "component")

    summary = (
        edges[edges[attribute]]
        .groupby("component")
        .agg(edge_count=("length", "size"), length_km=("length", "sum"))
    )
    summary["length_km"] = (summary["length_km"] / 1000).round(3)
    summary["share"] = (summary["length_km"] / summary["length_km"].sum()).round(4)
    return summary


def link_short_gaps(
    graph: nx.Graph, edges: gpd.GeoDataFrame, max_length: float = MAX_LINK_METERS
) -> None:
    distance, label, previous = grow_from_components(graph, "infra")
    links: set[tuple[str, str]] = set()
    for length, u, v in candidate_gaps(graph, distance, label, "infra").values():
        if length < max_length:
            links.update(gap_edges(u, v, previous))
    edges["link"] = [
        (min(u, v), max(u, v)) in links for u, v in zip(edges["u"], edges["v"])
    ]
    edges["bike"] = edges["infra"] | edges["link"]
    bike_by_edge = {
        (u, v): bike for u, v, bike in edges[["u", "v", "bike"]].itertuples(index=False)
    }
    nx.set_edge_attributes(graph, bike_by_edge, "bike")


def save_network(
    graph: nx.Graph,
    edges: gpd.GeoDataFrame,
    nodes: gpd.GeoDataFrame,
    output_path: Path = NETWORK_OUTPUT,
) -> None:
    nodes = nodes[nodes["node"].isin(graph.nodes)].copy()
    nodes["component"] = nodes["node"].map(nx.get_node_attributes(graph, "component"))
    output_path.unlink(missing_ok=True)
    edges.to_file(output_path, layer="krawedzie", driver="GPKG")
    nodes.to_file(output_path, layer="wezly", driver="GPKG")


def load_network(path: Path = NETWORK_OUTPUT) -> tuple[nx.Graph, gpd.GeoDataFrame]:
    edges = gpd.read_file(path, layer="krawedzie")
    graph = nx.from_pandas_edgelist(
        edges, "u", "v", edge_attr=["length", "infra", "link", "bike", "component"]
    )
    bike = edges[edges["bike"]]
    node_component = dict(zip(bike["u"], bike["component"]))
    node_component.update(zip(bike["v"], bike["component"]))
    nx.set_node_attributes(graph, -1, "component")
    nx.set_node_attributes(graph, node_component, "component")
    return graph, edges


def write_rows(rows: list[dict[str, object]], output_path: Path) -> None:
    with output_path.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def print_components(title: str, summary: pd.DataFrame) -> None:
    print(
        f"{title}: {len(summary)}, największa {summary['length_km'].iloc[0]:.0f} km "
        f"({summary['share'].iloc[0]:.1%}), składowe >= 1 km: "
        f"{(summary['length_km'] >= 1).sum()}"
    )


def main() -> None:
    print("Wczytywanie sieci ulic (kilka minut)...")
    edges, nodes = read_streets()
    infrastructure = gpd.read_file(INFRASTRUCTURE_INPUT).to_crs(METRIC_CRS)
    print(f"Krawędzie nieskierowane: {len(edges)}; odcinki ZDM: {len(infrastructure)}")

    coverage, statistics = match_infrastructure(edges, infrastructure)
    write_rows(statistics, MATCHING_OUTPUT)
    for row in statistics:
        print(
            f"bufor {row['distance_m']:.0f} m: przypisano {row['zdm_assigned_share']:.1%} "
            f"długości ZDM, {row['osm_matched_km']:.0f} km krawędzi OSM"
        )

    edges = edges.join(coverage)
    edges["infra"] = edges[f"coverage_{int(MATCH_DISTANCE_METERS)}"] >= MIN_COVERAGE
    graph, edges = build_network(edges)
    infra_summary = label_components(graph, edges, "infra")
    print(
        f"Graf: {graph.number_of_nodes()} węzłów, {graph.number_of_edges()} krawędzi, "
        f"{edges['length'].sum() / 1000:.0f} km, w tym infrastruktura "
        f"{infra_summary['length_km'].sum():.0f} km"
    )
    print_components("Składowe samej infrastruktury", infra_summary)

    link_short_gaps(graph, edges)
    summary = label_components(graph, edges, "bike")
    summary.to_csv(COMPONENTS_OUTPUT)
    print(
        f"Łączniki krótsze niż {MAX_LINK_METERS:.0f} m: {edges['link'].sum()} krawędzi, "
        f"{edges.loc[edges['link'], 'length'].sum() / 1000:.1f} km"
    )
    print_components("Składowe po dodaniu łączników", summary)

    save_network(graph, edges, nodes)
    print(f"Zapisano: {NETWORK_OUTPUT}, {MATCHING_OUTPUT}, {COMPONENTS_OUTPUT}")


if __name__ == "__main__":
    main()
