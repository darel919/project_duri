from __future__ import annotations

import copy
import unittest

from site_roads import NODE_SNAP_TOLERANCE_METERS, _attach_road_topology, _road_edge


def road_edge(identifier: int, points: list[list[float]]) -> dict:
    return {
        "id": f"osm-way-{identifier}",
        "source_way": identifier,
        "centerline": points,
        "width_m": 4.0,
        "width_samples_m": [4.0] * len(points),
    }


class SiteRoadTopologyTests(unittest.TestCase):
    def test_footway_uses_its_provisional_class_width(self) -> None:
        feature = {
            "id": "way/10",
            "properties": {
                "osm_id": 10,
                "source": "OpenStreetMap",
                "license": "ODbL-1.0",
                "highway": "footway",
            },
            "geometry": {
                "type": "LineString",
                "coordinates": [[101.203248, 1.251290], [101.203300, 1.251290]],
            },
        }

        result = _road_edge(feature)

        self.assertEqual(result["width_m"], 1.6)
        self.assertEqual(result["width_source"], "highway_class_estimate:footway")
        self.assertEqual(result["width_samples_left_m"], [0.8, 0.8])
        self.assertEqual(result["width_samples_right_m"], [0.8, 0.8])

    def test_explicit_private_access_is_not_candidate_walkable(self) -> None:
        feature = {
            "id": "way/11",
            "properties": {
                "osm_id": 11,
                "source": "OpenStreetMap",
                "license": "ODbL-1.0",
                "highway": "service",
                "access": "private",
            },
            "geometry": {
                "type": "LineString",
                "coordinates": [[101.203248, 1.251290], [101.203300, 1.251290]],
            },
        }

        result = _road_edge(feature)

        self.assertFalse(result["walkable"])
        self.assertEqual(result["permitted_traversal"]["pedestrian"], "prohibited")

    def test_shared_centerline_vertices_form_stable_junction_membership(self) -> None:
        edges = [
            road_edge(10, [[0.0, 0.0], [5.0, 0.0], [10.0, 0.0]]),
            road_edge(11, [[5.02, 0.0], [5.02, 5.0]]),
        ]
        reversed_edges = copy.deepcopy(list(reversed(edges)))

        nodes = _attach_road_topology(edges)
        reversed_nodes = _attach_road_topology(reversed_edges)

        self.assertEqual(nodes, reversed_nodes)
        junction = next(node for node in nodes if node["position_xz_m"] == [5.0, 0.0])
        self.assertEqual(junction["kind"], "junction")
        self.assertEqual(junction["degree"], 3)
        self.assertEqual(junction["incident_edge_ids"], ["osm-way-10", "osm-way-11"])
        self.assertTrue(all(junction["id"] in edge["junction_membership"] for edge in edges))
        self.assertTrue(all(len(edge["centerline_node_ids"]) == len(edge["centerline"]) for edge in edges))
        self.assertEqual(edges[1]["centerline"][0], [5.0, 0.0])

    def test_vertices_outside_snap_tolerance_remain_separate(self) -> None:
        edges = [
            road_edge(20, [[0.0, 0.0], [1.0, 0.0]]),
            road_edge(21, [[1.0 + NODE_SNAP_TOLERANCE_METERS + 0.01, 0.0], [2.0, 0.0]]),
        ]

        _attach_road_topology(edges)

        self.assertNotEqual(edges[0]["to_node"], edges[1]["from_node"])


if __name__ == "__main__":
    unittest.main()
