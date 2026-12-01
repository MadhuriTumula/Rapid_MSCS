"""All-pairs driving times on the study network.

Every pair of nodes gets its Dijkstra time on ``travel_time_seconds``. The
predecessor table lets a route be written as the road nodes it follows. A pair
with no directed path stays infinite. It is never replaced with a straight line.
The distance table sums OSM edge ``length`` along that same fastest path, so a
distance belongs to the route the time describes, not to the shortest route.
"""

import math

import networkx as nx
import numpy as np

from utils.exceptions import ProjectError

METERS_PER_MILE = 1609.344


class NodeTimes:
    """Minutes between driving nodes, with paths and path distances on demand."""

    def __init__(
        self,
        node_ids: list,
        minutes: np.ndarray,
        predecessors: np.ndarray,
        coordinates: dict,
        meters: np.ndarray | None = None,
    ):
        if minutes.shape != (len(node_ids), len(node_ids)) or predecessors.shape != minutes.shape:
            raise ProjectError("travel-time and predecessor tables must be square and match the node list")
        if meters is not None and meters.shape != minutes.shape:
            raise ProjectError("the distance table must match the travel-time table")
        self.node_ids = list(node_ids)
        self.index = {node: position for position, node in enumerate(self.node_ids)}
        self.minutes = minutes
        self.predecessors = predecessors
        self.coordinates = coordinates
        self.meters = meters

    @classmethod
    def from_graph(cls, graph: nx.MultiDiGraph, weight: str = "travel_time_seconds") -> "NodeTimes":
        node_ids = list(graph.nodes)
        if not node_ids:
            raise ProjectError("the driving graph has no nodes")
        index = {node: position for position, node in enumerate(node_ids)}
        size = len(node_ids)
        minutes = np.full((size, size), math.inf)
        meters = np.full((size, size), math.inf)
        predecessors = np.full((size, size), -1, dtype=np.int32)
        edge_meters = _fastest_edge_meters(graph, weight)
        for source in node_ids:
            row = index[source]
            preds, seconds = nx.dijkstra_predecessor_and_distance(graph, source, weight=weight)
            # Dijkstra finalizes a predecessor before the node it leads to, so
            # the predecessor's distance is already set when the node is reached.
            for target, value in seconds.items():
                column = index[target]
                minutes[row, column] = float(value) / 60.0
                options = preds.get(target) or []
                if options:
                    previous = min(options, key=lambda item: index[item])
                    predecessors[row, column] = index[previous]
                    if edge_meters is not None:
                        meters[row, column] = meters[row, index[previous]] + edge_meters[(previous, target)]
                else:
                    meters[row, column] = 0.0
        coordinates = {
            node: (float(data["y"]), float(data["x"]))
            for node, data in graph.nodes(data=True)
            if "x" in data and "y" in data
        }
        return cls(node_ids, minutes, predecessors, coordinates, None if edge_meters is None else meters)

    def scaled(self, multiplier: float) -> "NodeTimes":
        """The same paths and distances with every time multiplied."""
        return NodeTimes(self.node_ids, self.minutes * multiplier, self.predecessors, self.coordinates, self.meters)

    def time(self, origin, destination) -> float:
        """Minutes from origin to destination. Infinite when no directed path exists."""
        try:
            return float(self.minutes[self.index[origin], self.index[destination]])
        except KeyError as exc:
            raise ProjectError(f"node {exc.args[0]} is not in the travel-time table") from exc

    def miles(self, origin, destination) -> float:
        """Road miles along the fastest path. Infinite when no directed path exists."""
        if self.meters is None:
            raise ProjectError("this travel-time table was built without distances")
        try:
            return float(self.meters[self.index[origin], self.index[destination]]) / METERS_PER_MILE
        except KeyError as exc:
            raise ProjectError(f"node {exc.args[0]} is not in the travel-time table") from exc

    def path(self, origin, destination) -> list:
        """Road nodes from origin to destination, both included."""
        start = self.index[origin]
        end = self.index[destination]
        if start == end:
            return [origin]
        if not math.isfinite(self.minutes[start, end]):
            raise ProjectError(f"no driving path from {origin} to {destination}")
        nodes = [end]
        current = end
        for _step in range(len(self.node_ids)):
            previous = int(self.predecessors[start, current])
            if previous < 0:
                raise ProjectError(f"the predecessor table is broken between {origin} and {destination}")
            nodes.append(previous)
            if previous == start:
                return [self.node_ids[position] for position in reversed(nodes)]
            current = previous
        raise ProjectError(f"the path from {origin} to {destination} did not terminate")

    def latlon(self, node) -> tuple[float, float]:
        if node not in self.coordinates:
            raise ProjectError(f"node {node} has no coordinate")
        return self.coordinates[node]


def _fastest_edge_meters(graph: nx.MultiDiGraph, weight: str) -> dict | None:
    """Length of the lowest-weight edge between each connected node pair.

    None when no edge has a length. A graph where only some edges have one is rejected.
    """
    has_length = [data.get("length") is not None for _origin, _destination, data in graph.edges(data=True)]
    if not any(has_length):
        return None
    best: dict = {}
    for origin, destination, data in graph.edges(data=True):
        if data.get("length") is None:
            raise ProjectError(f"edge {origin}->{destination} has no length")
        key = (origin, destination)
        candidate = (float(data[weight]), float(data["length"]))
        if key not in best or candidate < best[key]:
            best[key] = candidate
    return {key: length for key, (_weight, length) in best.items()}
