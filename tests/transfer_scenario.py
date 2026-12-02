import json
import unittest

from tests.test_trial import TrialCase

LEFT = (0, 0)
RIGHT = (0, 1)


def origin(impression, cell, units):
    return {"impression_id": impression["impression_id"], "cell": list(cell), "units": units}


class TransferScenario(TrialCase):
    def papers(self, tag):
        donor, receiver = f"{tag}-donor", f"{tag}-receiver"
        self.add_run(donor)
        self.add_run(receiver)
        paired = self.request("POST", "/transfer-pairs", {
            "donor_run_id": donor, "receiver_run_id": receiver,
        }, 201)
        return donor, receiver, paired["pair_id"]

    def move(self, key, pair, cell=LEFT, status=200):
        return self.request("POST", "/transfers", {
            "request_id": key, "pair_id": pair, "from_cell": cell, "to_cell": LEFT,
        }, status)

    def bundle(self, key, *proofs, status=200):
        return self.request("POST", "/lifts", {
            "request_id": key,
            "selections": [{"proof_id": proof["proof_id"], "cell": LEFT} for proof in proofs],
        }, status)

    def current(self, run):
        return self.request("GET", f"/runs/{run}/current")

    def seal(self, run, proof, status=200):
        return self.request("POST", f"/runs/{run}/closeout", {"proof_id": proof["proof_id"]}, status)

    def lookup(self, path, key, status=200):
        return self.request("GET", f"/{path}/{key}", status=status)

    def assert_removed(self, receipt, expected):
        actual = {(item["run_id"], tuple(item["cell"])): item["sources"]
                  for item in receipt["removed"]}
        self.assertEqual(len(actual), len(receipt["removed"]))
        self.assertEqual(actual.keys(), expected.keys())
        for location, sources in expected.items():
            self.assertCountEqual(actual[location], sources)
        self.assertEqual(receipt["changed"], bool(expected))

    def test_mixed_papers(self):
        donor, receiver, pair = self.papers("mixed")
        right_stencil = self.publish([list(RIGHT)])["stencil_id"]
        blue_left = self.print_ink("blue", run=donor)
        blue_right = self.print_ink("blue", right_stencil, run=donor)
        p = self.proof(donor)
        t1 = self.move("mixed-b", pair)
        q = self.proof(receiver)
        t2 = self.move("mixed-a", pair, RIGHT)
        for receipt, key, impression, cell in ((t1, "mixed-b", blue_left, LEFT),
                                                (t2, "mixed-a", blue_right, RIGHT)):
            self.assertEqual(receipt["request_id"], key)
            self.assertEqual(receipt["pair_id"], pair)
            self.assertEqual(receipt["impression_id"], impression["impression_id"])
            self.assertEqual(receipt["origin_cell"], list(cell))
            self.assertEqual(receipt["from_cell"], list(cell))
            self.assertEqual(receipt["to_cell"], list(LEFT))
        left = origin(blue_left, LEFT, 1)
        right = origin(blue_right, RIGHT, 1)
        before = [self.current(donor), self.current(receiver)]
        self.assertEqual([item["colors"] for item in before], [[["blue", "blue"]], [["blue", None]]])
        self.assertEqual(before[0]["sources"], [[[left], [right]]])
        self.assertCountEqual(before[1]["sources"][0][0], [left, right])
        self.bundle("mixed-lift", p, q, status=409)
        self.lift("mixed-single", p, status=409)
        self.assertEqual([self.current(donor), self.current(receiver)], before)
        self.lookup("lifts", "mixed-lift", status=404)
        self.lookup("lifts", "mixed-single", status=404)
        r = self.proof(receiver)
        result = self.bundle("mixed-lift", p, r)
        self.assert_removed(result, {(donor, LEFT): [left], (receiver, LEFT): [left, right]})
        self.assertEqual(self.colors(donor), [[None, "blue"]])
        self.assertEqual(self.colors(receiver), [[None, None]])
        final_proofs = [self.proof(run) for run in (donor, receiver)]
        reports = [self.seal(run, proof) for run, proof in zip((donor, receiver), final_proofs)]
        self.assertEqual(reports[0]["sources"], [[[], [right]]])
        self.assertEqual(reports[1]["sources"], [[[], []]])
        for report in reports:
            self.assertCountEqual(report["transfers"], [t1, t2])
            self.assertEqual(report["lifts"], [result])
        self.reopen()
        for proof in (p, q, r):
            self.assertEqual(self.lookup("proofs", proof["proof_id"]), proof)
        for report in reports:
            self.assertEqual(self.lookup("closeouts", report["closeout_id"]), report)
        self.assertEqual(self.lookup("transfers", "mixed-b"), t1)
        self.assertEqual(self.lookup("lifts", "mixed-lift"), result)
        self.assertEqual(self.move("mixed-b", pair), t1)
        self.assertEqual(self.bundle("mixed-lift", p, r), result)
        self.move("mixed-b", pair, RIGHT, status=409)
        self.bundle("mixed-lift", p, q, status=409)
        self.bundle("mixed-lift-new", p, r, status=409)
        self.move("mixed-transfer-new", pair, RIGHT, status=409)
        print(json.dumps({"case": "mixed_papers", "lift": result, "closeouts": reports}, ensure_ascii=False))

    def test_overlapping_and_complementary_proofs(self):
        donor, receiver, pair = self.papers("portion")
        blue = self.print_ink("blue", run=donor)
        self.move("portion-first", pair)
        q, q2, s = self.proof(receiver), self.proof(receiver), self.proof(donor)
        for proof in (q, q2, s):
            self.assertEqual(proof["sources"][0][0], [origin(blue, LEFT, 1)])
        self.move("portion-second", pair)
        before = self.current(receiver)
        self.assertEqual(before["sources"][0][0], [origin(blue, LEFT, 2)])
        self.bundle("portion-lift", q, q2, status=409)
        self.assertEqual(self.current(receiver), before)
        self.assertEqual(self.colors(donor), [[None, None]])
        self.lookup("lifts", "portion-lift", status=404)
        success = self.bundle("portion-lift", s, q)
        self.assert_removed(success, {(receiver, LEFT): [origin(blue, LEFT, 2)]})
        self.assertEqual(self.colors(receiver), [[None, None]])
        self.assert_removed(self.lift("portion-gone", q), {})
        print(json.dumps({"case": "proof_coverage", "lift": success}, ensure_ascii=False))

    def test_same_totals_with_replacement_and_closed_target(self):
        donor, receiver, pair = self.papers("replacement")
        blue = self.print_ink("blue", run=donor)
        donor_proof = self.proof(donor)
        self.move("replacement-first", pair)
        old = self.proof(receiver)
        self.print_ink("red", run=receiver)
        cover = self.proof(receiver)
        self.assert_removed(self.lift("replacement-hidden", old), {(receiver, LEFT): [origin(blue, LEFT, 1)]})
        self.assertEqual(self.colors(receiver), [["red", None]])
        self.lift("replacement-uncover", cover)
        self.assertEqual(self.colors(receiver), [[None, None]])
        self.move("replacement-second", pair)
        self.assertEqual(self.current(receiver)["sources"], old["sources"])
        self.seal(receiver, old, status=409)
        report = self.seal(receiver, self.proof(receiver))
        self.lift("replacement-closed-target", donor_proof, status=409)
        self.lookup("lifts", "replacement-closed-target", status=404)
        self.assertEqual(self.lookup("closeouts", report["closeout_id"]), report)
        self.assertEqual(self.colors(receiver), [["blue", None]])


if __name__ == "__main__":
    unittest.main()
