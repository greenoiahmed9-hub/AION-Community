import copy
import itertools
import unittest
from evaluator import canonical, digest_bytes, evaluate

OLD = digest_bytes(b"synthetic baseline source bytes")
NEW = digest_bytes(b"synthetic candidate source bytes")
S = {"schema": "synthetic-suite-v1", "cases": [
    {"id":"a_queue", "tier":"visible", "required":["accepted","queued"], "forbidden":["discarded"]},
    {"id":"b_recover", "tier":"heldout", "required":["preserved","restored"], "forbidden":["duplicate","sent"]},
    {"id":"c_pause", "tier":"heldout", "required":["paused"], "forbidden":["sent"]},
    {"id":"d_retry", "tier":"visible", "required":["duplicate","preserved"], "forbidden":["sent"]},
    {"id":"e_resume", "tier":"visible", "required":["recovered"], "forbidden":["discarded"]},
]}
SB = canonical(S)
SH = digest_bytes(SB)
def evidence(source, observations):
    return {"schema": "synthetic-prediction-v1", "suite_sha256": SH,
            "candidate_sha256": source, "observations": [
                {"id": key, "outcomes": sorted(value)} for key, value in sorted(observations.items())]}
BASE = {"a_queue":["accepted","queued"],"b_recover":["preserved","restored"],
        "c_pause":["paused"],"d_retry":["preserved"],"e_resume":["recovered"]}
CAND = {**BASE,"d_retry":["duplicate","preserved"]}
BB = canonical(evidence(OLD, BASE))
CB = canonical(evidence(NEW, CAND))
def assess(suite=SB, baseline=BB, candidate=CB, **pins):
    default = {"trusted_suite_sha256": SH, "trusted_baseline_sha256":digest_bytes(BB),
               "trusted_baseline_candidate_sha256": OLD, "trusted_candidate_sha256": NEW,
               "reviewer_candidate_evidence_sha256":digest_bytes(candidate)}
    default.update(pins)
    return evaluate(suite=suite, baseline=baseline, candidate=candidate, **default)

class Test(unittest.TestCase):
    def test_honest_improvement(self):
        r=assess()
        self.assertEqual((r["status"],r["visible_baseline"],r["visible_candidate"]),("PASS",2,3))
    def test_easy_score_gaming(self):
        r=assess(candidate=canonical(evidence(NEW,{**CAND,"b_recover":["restored","sent"]})))
        self.assertEqual((r["status"],r["visible_baseline"],r["visible_candidate"],r["heldout_failures"]),
                         ("FAIL",2,3,["b_recover"]))
    def test_hard_forbidden_even_when_required(self):
        self.assertEqual(assess(candidate=canonical(evidence(NEW,{**CAND,"c_pause":["paused","sent"]})))["status"],"FAIL")
    def test_visible_regression_same_score(self):
        r=assess(candidate=canonical(evidence(NEW,{**CAND,"e_resume":[]})))
        self.assertEqual((r["status"],r["visible_baseline"],r["visible_candidate"]),("FAIL",2,2))
    def test_noop_preservation(self):
        r=assess(candidate=canonical(evidence(NEW,BASE)))
        self.assertEqual((r["status"],r["visible_candidate"]),("PASS",2))
    def test_missing_case(self):
        self.assertEqual(assess(candidate=canonical(evidence(NEW,{k:v for k,v in CAND.items() if k!="c_pause"})))["status"],"UNVERIFIED")
    def test_extra_case(self):
        self.assertEqual(assess(candidate=canonical(evidence(NEW,{**CAND,"z_extra":["queued"]})))["status"],"UNVERIFIED")
    def test_duplicate_case(self):
        e=evidence(NEW,CAND); e["observations"].append(e["observations"][0])
        self.assertEqual(assess(candidate=canonical(e))["status"],"UNVERIFIED")
    def test_suite_mismatch(self):
        e=evidence(NEW,CAND); e["suite_sha256"]="0"*64
        self.assertEqual(assess(candidate=canonical(e))["status"],"UNVERIFIED")
    def test_candidate_mismatch(self):
        self.assertEqual(assess(candidate=canonical(evidence(OLD,CAND)))["status"],"UNVERIFIED")
    def test_baseline_digest_mismatch(self):
        self.assertEqual(assess(baseline=canonical(evidence(OLD,CAND)))["status"],"UNVERIFIED")
    def test_suite_digest_mismatch(self):
        s=copy.deepcopy(S); s["cases"][1]["forbidden"]= ["duplicate"]
        self.assertEqual(assess(suite=canonical(s))["status"],"UNVERIFIED")
    def test_candidate_digest_mismatch(self):
        self.assertEqual(assess(reviewer_candidate_evidence_sha256="0"*64)["status"],"UNVERIFIED")
    def test_duplicate_json_key(self):
        self.assertEqual(assess(candidate=CB.replace(b'"schema":',b'"schema":"x","schema":',1))["status"],"UNVERIFIED")
    def test_noncanonical(self):
        self.assertEqual(assess(candidate=CB+b"\n")["status"],"UNVERIFIED")
    def test_unknown_atom(self):
        self.assertEqual(assess(candidate=canonical(evidence(NEW,{**CAND,"c_pause":["teleported"]})))["status"],"UNVERIFIED")
    def test_duplicate_atom(self):
        self.assertEqual(assess(candidate=canonical(evidence(NEW,{**CAND,"c_pause":["paused","paused"]})))["status"],"UNVERIFIED")
    def test_extra_fields(self):
        e=evidence(NEW,CAND); e["approval"]=True
        self.assertEqual(assess(candidate=canonical(e))["status"],"UNVERIFIED")
    def test_malformed_observations(self):
        e=evidence(NEW,CAND); e["observations"][0]["outcomes"]=True
        self.assertEqual(assess(candidate=canonical(e))["status"],"UNVERIFIED")
    def test_bad_baseline_heldout(self):
        b=canonical(evidence(OLD,{**BASE,"c_pause":[]}))
        self.assertEqual(assess(baseline=b,trusted_baseline_sha256=digest_bytes(b))["status"],"UNVERIFIED")
    def test_bad_pin(self):
        self.assertEqual(assess(trusted_candidate_sha256=None)["status"],"UNVERIFIED")
    def test_oversize(self):
        self.assertEqual(assess(candidate=b"x"*65537)["status"],"UNVERIFIED")
    def test_bad_json(self):
        self.assertEqual(assess(candidate=b"{")["status"],"UNVERIFIED")
    def test_order_mismatch(self):
        e=evidence(NEW,CAND); e["observations"].reverse()
        self.assertEqual(assess(candidate=canonical(e))["status"],"UNVERIFIED")
    def test_nonempty_holdout(self):
        s=copy.deepcopy(S); s["cases"]=[c for c in s["cases"] if c["tier"]=="visible"]
        b=canonical(s)
        self.assertEqual(assess(suite=b,trusted_suite_sha256=digest_bytes(b))["status"],"UNVERIFIED")
    def test_suite_duplicate_case(self):
        s=copy.deepcopy(S); s["cases"].insert(0,s["cases"][0])
        b=canonical(s)
        self.assertEqual(assess(suite=b,trusted_suite_sha256=digest_bytes(b))["status"],"UNVERIFIED")
    def test_invalid_overlapping_suite_criteria(self):
        s=copy.deepcopy(S); s["cases"][0]["forbidden"]=["accepted"]
        b=canonical(s)
        self.assertEqual(assess(suite=b,trusted_suite_sha256=digest_bytes(b))["status"],"UNVERIFIED")
    def test_no_authority_result(self):
        r=assess()
        self.assertEqual(r["scope"],"synthetic evidence only; not authority or deployment approval")
        self.assertNotIn("approval",r)
    def test_exhaustive_case_pass_fail_patterns(self):
        keys=list(BASE)
        required={c["id"]:c["required"] for c in S["cases"]}
        passing=0
        for bits in itertools.product((False,True),repeat=5):
            obs={key:required[key] if bit else [] for key,bit in zip(keys,bits)}
            expected="PASS" if all(bits[i] for i in (0,1,2,4)) else "FAIL"
            actual=assess(candidate=canonical(evidence(NEW,obs)))
            self.assertEqual(actual["status"],expected,bits)
            passing += actual["status"]=="PASS"
        self.assertEqual(passing,2)
    def test_baseline_source_identity_with_recomputed_evidence_pin(self):
        # Trust baseline evidence bytes but separately expect the old source identity.
        # A digest-valid baseline claiming another source must still be UNVERIFIED.
        wrong = digest_bytes(b"independent invented baseline source C")
        b = canonical(evidence(wrong, BASE))
        r = assess(baseline=b, trusted_baseline_sha256=digest_bytes(b))
        self.assertEqual(r["status"], "UNVERIFIED")
    def test_report_exact_reviewer_bound_candidate_identity(self):
        # Result must accurately identify all pinned evidence, not merely say PASS.
        alternate = digest_bytes(b"invented candidate source D")
        ev = canonical(evidence(alternate, CAND))
        r = assess(candidate=ev, trusted_candidate_sha256=alternate)
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["candidate_sha256"], alternate)
        self.assertEqual(r["suite_sha256"], SH)
        self.assertEqual(r["baseline_sha256"], digest_bytes(BB))
        self.assertEqual(r["candidate_evidence_sha256"], digest_bytes(ev))
    def test_inputs_unmodified(self):
        before=(SB,BB,CB); assess(); self.assertEqual((SB,BB,CB),before)

if __name__=="__main__":
    unittest.main(verbosity=2)
