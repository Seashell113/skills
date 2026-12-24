"""Synthetic CLI regressions for optional report cards."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_evidence_bundle import example, SCRIPTS
from render import grounded_item


class OptionalReplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.work = self.root / "work"
        self.out = self.root / "out.html"
        self.path = self.root / "bundle.json"
        self.bundle = example()
        self.bundle["sources"][0]["id"] = "current"
        self.aggregate()
        self.inputs = self.work / "insights"
        self.inputs.mkdir()
        (self.inputs / "project_areas.json").write_text(json.dumps({"areas": [
            {"name": "BODY_MARKER", "session_count": 1}]}))

    def cli(self, cmd, *args):
        return subprocess.run([sys.executable, "-B", str(SCRIPTS / (cmd + ".py")),
                               "--home", self.root, *args], text=True, capture_output=True, check=True)

    def aggregate(self):
        self.path.write_text(json.dumps(self.bundle))
        self.cli("aggregate", "--evidence-bundle", self.path)

    def cards(self, *refs):
        for name, field in (("knowledge_findings", "findings"), ("infrastructure_effectiveness", "assessments")):
            cards = [{"title": name + str(i), "finding": "value", "observed_result": "value",
                      "evidence": ids} for i, ids in enumerate(refs)]
            (self.inputs / (name + ".json")).write_text(json.dumps({"intro": "INIT_MARKER", field: cards}))

    def render(self):
        before = {p: p.read_bytes() for p in self.inputs.glob("*.json")}
        self.cli("render", "--out", self.out)
        html = self.out.read_text()
        self.assertIn("BODY_MARKER", html)
        self.assertEqual(before, {p: p.read_bytes() for p in self.inputs.glob("*.json")})
        return html

    def test_unchanged_bundle(self):
        self.cards(["current"])
        aggregate = self.work / "aggregated.json"
        os.utime(aggregate, (1600000000, 1600000000))
        original_mtime = aggregate.stat().st_mtime_ns
        before = self.render()
        self.assertIn("knowledge_findings0", before)
        self.aggregate()
        self.assertEqual(aggregate.stat().st_mtime_ns, original_mtime)
        self.assertEqual(before, self.render())

    def test_same_id_different_content(self):
        self.cards(["current"])
        self.assertIn("infrastructure_effectiveness0", self.render())
        self.bundle["sources"][0]["summary"] = "new source content"
        self.aggregate()
        html = self.render()
        self.assertNotIn("knowledge_findings0", html)
        self.assertNotIn("infrastructure_effectiveness0", html)

    def test_mixed_cards_and_mixed_evidence(self):
        self.cards(["current"], ["old"], ["current", "old"], [])
        html = self.render()
        for name in ("knowledge_findings", "infrastructure_effectiveness"):
            self.assertIn(name + "0", html)
            for i in (1, 2, 3):
                self.assertNotIn(name + str(i), html)
        self.assertNotIn("INIT_MARKER", html)

    def test_inventory_only_fallback_requires_absent_evidence(self):
        card = {"candidate_id": "verified"}
        self.assertTrue(grounded_item(card, {"current"}, {"verified"}))
        for bad in (None, [], "current", ["current", "old"]):
            with self.subTest(evidence=bad):
                self.assertFalse(grounded_item(dict(card, evidence=bad), {"current"}, {"verified"}))

    def test_missing_source_and_old_section(self):
        self.cards(["old"])
        self.assertNotIn("knowledge_findings0", self.render())
        self.cards(["current"])
        for p in self.inputs.glob("*.json"):
            os.utime(p, (1600000000, 1600000000))
        self.assertNotIn("knowledge_findings0", self.render())
