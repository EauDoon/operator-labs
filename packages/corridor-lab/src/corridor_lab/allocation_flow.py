"""Bounded integer min-cost maximum flow for a declared bipartite route network."""

from dataclasses import dataclass
from heapq import heappop, heappush


@dataclass
class Edge:
    target: int
    reverse: int
    remaining: int
    cost: int


def _add(graph, source, target, capacity, cost):
    edge = Edge(target, len(graph[target]), capacity, cost)
    back = Edge(source, len(graph[source]), 0, -cost)
    graph[source].append(edge)
    graph[target].append(back)
    return edge


def allocate_units(demand, capacity, costs, *, minimum=None):
    """Maximize throughput, then minimize the sum of nonnegative integer unit costs."""
    cases, routes = sorted(demand), sorted(capacity)
    case_node = {name: i for i, name in enumerate(cases, 1)}
    route_node = {name: i for i, name in enumerate(routes, 1 + len(cases))}
    sink = len(cases) + len(routes) + 1
    graph = [[] for _ in range(sink + 1)]
    # All lane costs are nonnegative. This penalty exceeds the entire possible
    # economic spread, so a served minimum unit has priority over an excess one.
    excess_cost = 1 + sum(demand.values()) * max(costs.values(), default=0) if minimum is not None else 0
    for case in cases:
        guaranteed = minimum[case] if minimum is not None else demand[case]
        _add(graph, 0, case_node[case], guaranteed, 0)
        if guaranteed < demand[case]:
            _add(graph, 0, case_node[case], demand[case] - guaranteed, excess_cost)
    links = {}
    for (case, route), cost in sorted(costs.items()):
        limit = min(demand[case], capacity[route])
        edge = _add(graph, case_node[case], route_node[route], limit, cost)
        links[case, route] = (limit, edge)
    for route in routes:
        _add(graph, route_node[route], sink, capacity[route], 0)

    # Reverse edges let an earlier assignment move to another route. Reduced
    # costs remain nonnegative after each shortest path, including those edges.
    potential = [0] * len(graph)
    while True:
        parent = [None] * len(graph)
        distance = [None] * len(graph)
        distance[0] = 0
        queue = [(0, 0)]
        while queue:
            dist, node = heappop(queue)
            if dist != distance[node]:
                continue
            for i, edge in enumerate(graph[node]):
                if not edge.remaining:
                    continue
                candidate = dist + edge.cost + potential[node] - potential[edge.target]
                if distance[edge.target] is None or candidate < distance[edge.target]:
                    distance[edge.target] = candidate
                    parent[edge.target] = (node, i)
                    heappush(queue, (candidate, edge.target))
        if distance[sink] is None:
            break
        for node, dist in enumerate(distance):
            if dist is not None:
                potential[node] += dist
        node, path = sink, []
        while node:
            last, i = parent[node]
            path.append(graph[last][i])
            node = last
        amount = min(edge.remaining for edge in path)
        for edge in path:
            edge.remaining -= amount
            graph[edge.target][edge.reverse].remaining += amount
    return {key: limit - edge.remaining for key, (limit, edge) in links.items() if limit != edge.remaining}
