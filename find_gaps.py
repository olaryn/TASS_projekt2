from math import inf
from pathlib import Path

import geopandas as gpd
import networkx as nx
import pandas as pd
import shapely

from build_bike_network import METRIC_CRS, load_network
from graph_search import candidate_gaps, gap_edges, grow_from_components

CANDIDATES_OUTPUT = Path("data/luki_kandydaci.csv")
GAPS_OUTPUT = Path("data/luki_spojnosc.geojson")
LENGTH_BINS = (0, 100, 300, 1000, inf)


def connect_components(
    candidates: dict[tuple[int, int], tuple[float, str, str]],
) -> list[tuple[int, int]]:
    component_graph = nx.Graph()
    for (first, second), (length, _, _) in candidates.items():
        component_graph.add_edge(first, second, length=length)
    tree = nx.minimum_spanning_tree(component_graph, weight="length")
    return sorted(tuple(sorted(pair)) for pair in tree.edges)


def gap_geometries(
    pairs: list[tuple[int, int]],
    candidates: dict[tuple[int, int], tuple[float, str, str]],
    previous: dict[str, str],
    edges: gpd.GeoDataFrame,
) -> gpd.GeoDataFrame:
    edge_geometry = {
        (min(u, v), max(u, v)): geometry
        for u, v, geometry in edges[["u", "v", "geometry"]].itertuples(index=False)
    }
    used_edges: set[tuple[str, str]] = set()
    rows = []
    for pair in sorted(pairs, key=lambda pair: candidates[pair][0]):
        length, u, v = candidates[pair]
        keys = gap_edges(u, v, previous)
        new_length = sum(
            edge_geometry[key].length for key in keys if key not in used_edges
        )
        used_edges.update(keys)
        rows.append(
            {
                "component_a": pair[0],
                "component_b": pair[1],
                "length_m": round(length, 1),
                "new_length_m": round(new_length, 1),
                "geometry": shapely.line_merge(
                    shapely.union_all([edge_geometry[key] for key in keys])
                ),
            }
        )
    return gpd.GeoDataFrame(rows, crs=METRIC_CRS)


def main() -> None:
    graph, edges = load_network()
    components = edges.loc[edges["bike"], "component"].nunique()
    print(f"Graf: {graph.number_of_nodes()} węzłów; składowe sieci rowerowej: {components}")

    distance, label, previous = grow_from_components(graph)
    candidates = candidate_gaps(graph, distance, label)
    pd.DataFrame(
        [
            {"component_a": a, "component_b": b, "length_m": round(length, 1)}
            for (a, b), (length, _, _) in candidates.items()
        ]
    ).sort_values("length_m").to_csv(CANDIDATES_OUTPUT, index=False)
    print(f"Kandydackie luki między sąsiednimi składowymi: {len(candidates)}")

    gaps = gap_geometries(connect_components(candidates), candidates, previous, edges)
    print(
        f"Luki domykające graf: {len(gaps)}, "
        f"łącznie {gaps['new_length_m'].sum() / 1000:.1f} km nowych odcinków"
    )
    counts = pd.cut(gaps["length_m"], LENGTH_BINS, right=False).value_counts(sort=False)
    for interval, count in counts.items():
        print(f"  długość {interval}: {count}")
    print(gaps.nlargest(5, "length_m")[["component_a", "component_b", "length_m"]])

    gaps.to_crs("EPSG:4326").to_file(GAPS_OUTPUT, driver="GeoJSON")
    print(f"Zapisano: {CANDIDATES_OUTPUT}, {GAPS_OUTPUT}")


if __name__ == "__main__":
    main()
