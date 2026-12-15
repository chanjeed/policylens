"""Gate tests use only the local OpenVEX document and synthetic Trivy rows."""

import json
import unittest
from unittest.mock import patch
from urllib.parse import unquote

from check_vex import DOCUMENT, MEDCPT_COMPOSE, MEDCPT_OVERLAY, PROFILES, assess, decisions
from reviewed_pair import bind

REVIEWED_COMPOSE, LIBRARY_COMPOSE = (key for key in PROFILES if key != MEDCPT_COMPOSE)


class VexTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(DOCUMENT.read_text())
        first = self.doc["statements"][0]
        product = first["products"][0]
        self.digest = unquote(product["@id"].split("@")[1])
        self.images = PROFILES[REVIEWED_COMPOSE].copy()
        self.row = {"VulnerabilityID": first["vulnerability"]["name"], "Severity": "HIGH",
                    "PkgIdentifier": {"PURL": product["subcomponents"][0]["@id"]}}
        self.report = {"ArtifactType": "container_image", "Metadata": {"ImageID": self.digest},
                       "Results": [{"Class": "os-pkgs", "Type": "debian", "Vulnerabilities": [self.row]}]}

    def evaluate(self, role="api", compose=REVIEWED_COMPOSE, code=10):
        self.images[role] = self.digest
        return assess(self.report, role, self.images, compose, self.doc, code)

    def test_reviewed_scope(self):
        index = decisions(self.doc)
        self.assertEqual(set(index.values()), {"not_affected"})
        for images in PROFILES.values():
            ids = [cve for (image, _, cve) in index
                   if unquote(image.split("@")[1]) in images.values()]
            self.assertEqual((len(set(ids)), len(ids)), (37, 90))
        self.assertEqual(self.evaluate()["blocking"], 0)

    def test_xml_decisions_require_the_reviewed_image_pair(self):
        xml = [s for s in self.doc["statements"] if any(
            "/libxml2@" in c["@id"] or "/libexpat1@" in c["@id"]
            for c in s["products"][0]["subcomponents"]
        ) and s["vulnerability"]["name"] != "CVE-2026-74860"]
        self.assertEqual(len(xml), 11)
        for statement in xml:
            self.row["VulnerabilityID"] = statement["vulnerability"]["name"]
            self.row["PkgIdentifier"]["PURL"] = statement["products"][0]["subcomponents"][0]["@id"]
            self.images = PROFILES[REVIEWED_COMPOSE].copy()
            self.assertEqual(self.evaluate()["blocking"], 0)
            self.images["frontend"] = PROFILES[LIBRARY_COMPOSE]["frontend"]
            self.assertEqual(self.evaluate()["blocking"], 1)

    def test_library_requires_separate_profile(self):
        self.assertEqual(self.evaluate(compose=LIBRARY_COMPOSE)["blocking"], 1)
        self.digest = PROFILES[LIBRARY_COMPOSE]["api"]
        self.images = PROFILES[LIBRARY_COMPOSE].copy()
        self.report["Metadata"]["ImageID"] = self.digest
        self.assertEqual(self.evaluate(compose=LIBRARY_COMPOSE)["blocking"], 0)
        self.assertEqual(self.evaluate()["blocking"], 1)

    def test_mismatched_rebuild_never_tags_either_image(self):
        with patch("reviewed_pair.manifest", side_effect=["sha256:" + x * 64 for x in "aabc"]), \
                patch("reviewed_pair.subprocess.run") as tag:
            with self.assertRaises(SystemExit):
                bind("test")
            tag.assert_not_called()

    def test_medcpt_requires_both_compose_hashes_and_the_pair(self):
        images = PROFILES[MEDCPT_COMPOSE].copy()
        self.report["Metadata"]["ImageID"] = images["api"]

        def blocked(overlay):
            return assess(self.report, "api", images, MEDCPT_COMPOSE, self.doc, 10, overlay)["blocking"]

        self.assertEqual(blocked(MEDCPT_OVERLAY), 0)
        self.assertEqual(blocked(None), 1)
        self.assertEqual(blocked("0" * 64), 1)
        images["frontend"] = PROFILES[LIBRARY_COMPOSE]["frontend"]
        self.assertEqual(blocked(MEDCPT_OVERLAY), 1)

    def test_pending_and_new_cves_block(self):
        pending = self.doc["statements"][0]
        pending["status"] = "under_investigation"
        pending["status_notes"] = "Review pending"
        del pending["justification"], pending["impact_statement"]
        self.assertEqual(self.evaluate()["blocking"], 1)
        self.assertEqual(self.evaluate()["findings"][0]["status"], "under_investigation")
        self.row["VulnerabilityID"] = "CVE-2099-9999"
        self.assertEqual(self.evaluate()["blocking"], 1)

    def test_other_deployment_or_image_blocks(self):
        self.assertEqual(self.evaluate(compose="unreviewed")["blocking"], 1)
        self.assertEqual(self.evaluate(role="frontend")["blocking"], 1)
        self.digest = "sha256:" + "0" * 64
        with self.assertRaises(ValueError):
            self.evaluate()
        self.report["Metadata"]["ImageID"] = self.digest
        self.assertEqual(self.evaluate()["blocking"], 1)

    def test_different_package_or_architecture_blocks(self):
        purl = self.row["PkgIdentifier"]["PURL"]
        for changed in ["", purl.replace("@", "@9"), purl.replace("arm64", "amd64")]:
            self.row["PkgIdentifier"]["PURL"] = changed
            self.assertEqual(self.evaluate()["blocking"], 1)

    def test_ambiguous_or_unjustified_decision_rejected(self):
        self.doc["statements"].append(self.doc["statements"][0])
        with self.assertRaises(ValueError):
            self.evaluate()
        self.doc["statements"].pop()
        self.doc["statements"][0]["impact_statement"] = ""
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_scanner_errors_and_missing_inventory_rejected(self):
        for code in (0, 1, 2):
            with self.assertRaises(ValueError):
                self.evaluate(code=code)
        self.report["Results"][0]["Vulnerabilities"] = []
        self.assertEqual(self.evaluate(code=0)["blocking"], 0)
        with self.assertRaises(ValueError):
            self.evaluate(code=10)
        self.report["Results"] = []
        with self.assertRaises(ValueError):
            self.evaluate(code=0)
