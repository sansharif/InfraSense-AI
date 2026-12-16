"""Offline checks. Does not call Gemini or require credentials."""
import json
import unittest
from io import BytesIO
from pathlib import Path

from PIL import Image
from infrasense_core import (
    RoadAssessment, assign_priority, build_report, compact_bytes, load_roads,
    payload_metrics, validate_image,
)


class CoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roads = load_roads(Path(__file__).with_name("Barrie_Road_Segments.geojson"))
        cls.road = cls.roads[1041]
        b = BytesIO()
        Image.new("RGB", (600, 600), "gray").save(b, format="JPEG")
        cls.image = b.getvalue()

    def observation(self, defect="pothole", severity="medium", uncertain=False):
        return RoadAssessment(
            defect_type=defect, severity=severity, observation="Test fixture",
            rationale="Not a real inspection", uncertain=uncertain,
            follow_up="Human review",
        )

    def test_data(self):
        self.assertEqual(len(self.roads), 3651)
        self.assertEqual(sum(
            1 for f in self.roads.values()
            if f["properties"].get("FULLNAME") == "BAYFIELD ST"
        ), 21)
        self.assertEqual(self.road["properties"]["FULLNAME"], "BAYFIELD ST")

    def test_priority(self):
        for severity, expected in [
            ("high", "High"), ("medium", "Medium"), ("low", "Low"),
            ("unknown", "Human Review"), ("none", "Human Review"),
        ]:
            self.assertEqual(assign_priority(self.observation(severity=severity)), expected)
        self.assertEqual(assign_priority(self.observation("pothole", "high", True)), "Human Review")
        self.assertEqual(assign_priority(self.observation("unclear", "unknown")), "Human Review")
        self.assertEqual(assign_priority(self.observation("no_visible_defect", "none")), "Routine")
        self.assertEqual(assign_priority(self.observation("no_visible_defect", "medium")), "Human Review")

    def test_image(self):
        self.assertEqual(validate_image(self.image).size, (600, 600))
        with self.assertRaises(Exception):
            validate_image(b"not an image")
        with self.assertRaises(ValueError):
            validate_image(b"")

    def test_demo_report(self):
        r = build_report(self.observation(), self.image, "demo.jpg", self.road, False, 2.72)
        self.assertFalse(r["location_verified"])
        self.assertIsNone(r["road_objectid"])
        self.assertEqual(r["demo_road_objectid"], 1041)
        self.assertTrue(r["review_required"])
        self.assertEqual(r["priority"], "Medium")
        self.assertEqual(json.loads(compact_bytes(r)), r)
        m = payload_metrics(r)
        self.assertEqual(m["compact"], len(compact_bytes(r)))
        self.assertAlmostEqual(m["reduction"], 100 * (1 - m["compact"] / len(self.image)))

    def test_self_reported_location(self):
        r = build_report(self.observation(), self.image, "demo.jpg", self.road, True, 1)
        self.assertEqual(r["road_objectid"], 1041)
        self.assertIsNone(r["demo_road_objectid"])
        self.assertFalse(r["location_verified"])
        self.assertEqual(r["location_status"], "self_reported")


if __name__ == "__main__":
    unittest.main(verbosity=2)
