import heapq
from math import inf

import networkx as nx


def grow_from_components(
    graph: nx.Graph, attribute: str = "bike"
) -> tuple[dict[str, float], dict[str, int], dict[str, str]]:
    distance: dict[str, float] = {}
    label: dict[str, int] = {}
    previous: dict[str, str] = {}
    queue: list[tuple[float, str]] = []
    for node, component in graph.nodes(data="component"):
        if component >= 0:
            distance[node] = 0.0
            label[node] = component
            queue.append((0.0, node))
    heapq.heapify(queue)

    while queue:
        node_distance, node = heapq.heappop(queue)
        if node_distance > distance[node]:
            continue
        for neighbor, data in graph[node].items():
            if data[attribute]:
                continue
            new_distance = node_distance + data["length"]
            if new_distance < distance.get(neighbor, inf):
                distance[neighbor] = new_distance
                label[neighbor] = label[node]
                previous[neighbor] = node
                heapq.heappush(queue, (new_distance, neighbor))
    return distance, label, previous


def candidate_gaps(
    graph: nx.Graph,
    distance: dict[str, float],
    label: dict[str, int],
    attribute: str = "bike",
) -> dict[tuple[int, int], tuple[float, str, str]]:
    best: dict[tuple[int, int], tuple[float, str, str]] = {}
    for u, v, data in graph.edges(data=True):
        if data[attribute] or u not in label or v not in label:
            continue
        first, second = label[u], label[v]
        if first == second:
            continue
        length = distance[u] + data["length"] + distance[v]
        pair = (min(first, second), max(first, second))
        if pair not in best or length < best[pair][0]:
            best[pair] = (length, u, v)
    return best


def trace_back(node: str, previous: dict[str, str]) -> list[str]:
    path = [node]
    while path[-1] in previous:
        path.append(previous[path[-1]])
    return path


def gap_edges(u: str, v: str, previous: dict[str, str]) -> list[tuple[str, str]]:
    path = trace_back(u, previous)[::-1] + trace_back(v, previous)
    return [(min(a, b), max(a, b)) for a, b in zip(path, path[1:])]
