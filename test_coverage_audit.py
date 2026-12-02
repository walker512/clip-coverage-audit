from copy import deepcopy
import json
from pathlib import Path
from random import Random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from coverage_audit import audit

HERE = Path(__file__).resolve().parent
DEMO = json.loads((HERE/"demo.json").read_text(encoding="utf-8"))


class CoverageTest(unittest.TestCase):
    def setUp(self):
        self.p = deepcopy(DEMO)

    def test_demo_against_summed_clip_duration_baseline(self):
        naive = sum(x["end_ms"]-x["start_ms"] for x in self.p["clips"]
                    if x["id"] in self.p["selected_ids"])
        self.assertGreaterEqual(naive,self.p["duration_ms"])
        r = audit(self.p)
        self.assertEqual(r["status"],"BLOCK")
        self.assertEqual(r["covered_ms"],9000)
        self.assertEqual(r["requirements"][0]["gaps"],[{"start_ms":6000,"end_ms":9000}])
        self.assertEqual(r["requirements"][1]["covered_ms"],2000)
        self.assertEqual(r["excluded_selected"],[{"id":"held","reasons":["FORBIDDEN"]}])
        self.assertEqual(r["repeated_scenes"],[{"scene_key":"paper-map","clip_ids":["opening","repeat-opening"]}])

    def test_alternative_closes_gap_and_touching_edges(self):
        self.p["selected_ids"] = ["opening","safe-alternative","closing"]
        r = audit(self.p)
        self.assertEqual(r["status"],"PASS")
        self.assertEqual(r["coverage"],[{"start_ms":0,"end_ms":12000}])
        self.assertEqual(r["covered_ms"],12000)

    def test_forbidden_and_ineligible_not_counted_twice(self):
        self.p["selected_ids"] = ["held"]
        self.p["clips"][2]["eligible"] = False
        r = audit(self.p)
        self.assertEqual(r["excluded_selected"],[{"id":"held","reasons":["FORBIDDEN","INELIGIBLE"]}])
        self.assertEqual(r["covered_ms"],0)
        self.assertEqual(r["requirements"][1]["gaps"],[{"start_ms":5000,"end_ms":10000}])

    def test_repeated_scene_is_independent_of_overlap(self):
        self.p["selected_ids"] = ["opening","safe-alternative","closing"]
        self.p["clips"][-1]["scene_key"] = "paper-map"
        r = audit(self.p)
        self.assertEqual(r["status"],"BLOCK")
        self.assertEqual(r["covered_ms"],12000)
        self.assertEqual(r["repeated_scenes"][0]["clip_ids"],["opening","safe-alternative"])

    def test_one_millisecond_gap(self):
        self.p["selected_ids"] = ["opening","safe-alternative","closing"]
        self.p["clips"][-1]["start_ms"] = 4001
        r = audit(self.p)
        self.assertEqual(r["requirements"][0]["gaps"],[{"start_ms":4000,"end_ms":4001}])
        self.assertEqual(r["requirements"][1]["gaps"],[])
        self.assertEqual(r["requirements"][0]["uncovered_ms"],1)

    def test_permutation_reproducibility(self):
        expected = audit(self.p)
        for key in ("clips","requirements","selected_ids","forbidden_ids"):
            self.p[key].reverse()
        self.assertEqual(audit(self.p),expected)

    def test_seeded_grid_oracle(self):
        rng = Random(1417)
        for _ in range(120):
            d = {"version":1,"duration_ms":40,"clips":[],"selected_ids":[],"forbidden_ids":[],"requirements":[]}
            seen = set()
            for n in range(rng.randrange(1,12)):
                a = rng.randrange(40)
                b = rng.randrange(a+1,41)
                clip = {"id":f"clip-{n}","scene_key":f"scene-{n}","start_ms":a,"end_ms":b,"eligible":bool(rng.randrange(2))}
                d["clips"].append(clip)
                selected, forbidden = bool(rng.randrange(2)),bool(rng.randrange(2))
                if selected:
                    d["selected_ids"].append(clip["id"])
                if forbidden:
                    d["forbidden_ids"].append(clip["id"])
                if selected and clip["eligible"] and not forbidden:
                    seen.update(range(a,b))
            for n in range(4):
                a = rng.randrange(40)
                d["requirements"].append({"id":f"r-{n}","start_ms":a,"end_ms":rng.randrange(a+1,41)})
            r = audit(d)
            self.assertEqual(r["covered_ms"],len(seen))
            for window, row in zip(d["requirements"],r["requirements"]):
                missing = set(range(window["start_ms"],window["end_ms"])) - seen
                actual = {i for gap in row["gaps"] for i in range(gap["start_ms"],gap["end_ms"])}
                self.assertEqual(missing,actual)
                self.assertEqual(row["uncovered_ms"],len(missing))

    def test_report_bound_does_not_truncate_counts(self):
        with patch("coverage_audit.MAX_FRAGMENT_REPORTS",1):
            report = audit(self.p)
        self.assertTrue(report["gaps_truncated"])
        self.assertEqual(report["total_gap_fragments"],2)
        self.assertEqual(report["requirements"][1]["uncovered_ms"],3000)
        self.assertEqual(report["requirements"][1]["gaps"],[])

    def test_invalid(self):
        for edits in [dict(version=True),dict(duration_ms=True),dict(requirements=[]),
                      dict(selected_ids=["opening","opening"]),dict(forbidden_ids=["not-in-catalog"])]:
            with self.subTest(edits=edits),self.assertRaises(ValueError):
                audit(dict(DEMO,**edits))
        for edits in [dict(start_ms=-1),dict(start_ms=4000),dict(end_ms=12001),
                      dict(end_ms=4000.0),dict(eligible=1),dict(media_file="not-supported")]:
            with self.subTest(edits=edits),self.assertRaises(ValueError):
                audit(dict(DEMO,clips=[dict(DEMO["clips"][0],**edits), *DEMO["clips"][1:]]))

    def test_cli_valid_block_and_malformed(self):
        cmd = [sys.executable,str(HERE/"coverage_audit.py")]
        fail = subprocess.run(cmd+[str(HERE/"demo.json")],capture_output=True)
        self.assertEqual(fail.returncode,1)
        self.assertEqual(json.loads(fail.stdout),audit(DEMO))
        self.p["selected_ids"] = ["opening","safe-alternative","closing"]
        with tempfile.TemporaryDirectory() as tem:
            fixture = Path(tem)/"test.json"
            fixture.write_text(json.dumps(self.p),encoding="utf-8")
            passed = subprocess.run(cmd+[str(fixture)],capture_output=True,check=True)
            self.assertEqual(json.loads(passed.stdout)["status"],"PASS")
            fixture.write_text('{"version":1,"version":1}',encoding="utf-8")
            rejected = subprocess.run(cmd+[str(fixture)],capture_output=True)
            self.assertEqual(rejected.returncode,2)
            self.assertEqual(rejected.stdout,b"")


if __name__=="__main__":
    unittest.main()
