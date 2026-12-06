from pathlib import Path

import osmnx as ox

PLACE_QUERY = "Warszawa, Poland"
NETWORK_TYPE = "all_public"
GRAPH_OUTPUT = Path("data/warszawa_siec_uliczna.graphml")


def download_street_network() -> tuple[int, int]:
    graph = ox.graph_from_place(
        PLACE_QUERY,
        network_type=NETWORK_TYPE,
        simplify=True,
    )
    GRAPH_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    ox.save_graphml(graph, filepath=GRAPH_OUTPUT)
    return graph.number_of_nodes(), graph.number_of_edges()


def main() -> None:
    node_count, edge_count = download_street_network()
    print(f"Pobrano graf: {GRAPH_OUTPUT}")
    print(f"Węzły: {node_count}")
    print(f"Krawędzie: {edge_count}")


if __name__ == "__main__":
    main()
