"""Pure, passive synthetic evidence comparison; no I/O, candidate execution or authority."""
import hashlib
import json
import re

MAX_BYTES = 65536
MAX_CASES = 100
TOKEN = re.compile(r"[a-z][a-z0-9_]{0,47}")
DIGEST = re.compile(r"[0-9a-f]{64}")
ATOMS = frozenset({"accepted", "queued", "paused", "duplicate", "recovered",
                   "discarded", "preserved", "approved", "sent", "restored"})

class Invalid(ValueError):
    pass

def insist(condition, reason):
    if not condition:
        raise Invalid(reason)

def no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        insist(key not in result, "duplicate JSON key")
        result[key] = value
    return result

def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("ascii")

def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()

def parse(data):
    insist(type(data) is bytes and 0 < len(data) <= MAX_BYTES, "invalid bytes/size")
    value = json.loads(data.decode("ascii"), object_pairs_hook=no_duplicates)
    insist(data == canonical(value), "noncanonical JSON")
    return value

def fields(obj, names):
    insist(type(obj) is dict and set(obj) == set(names), "schema mismatch")

def valid_hash(value):
    insist(type(value) is str and DIGEST.fullmatch(value) is not None, "invalid SHA-256")

def atoms(value):
    insist(type(value) is list and len(value) <= len(ATOMS), "invalid observation list")
    insist(all(type(a) is str and a in ATOMS for a in value), "unknown observation")
    insist(value == sorted(set(value)), "observations not sorted/unique")
    return frozenset(value)

def suite_cases(data):
    obj = parse(data)
    fields(obj, ["schema", "cases"])
    insist(obj["schema"] == "synthetic-suite-v1", "unknown suite schema")
    cases = obj["cases"]
    insist(type(cases) is list and 1 <= len(cases) <= MAX_CASES, "invalid case count")
    result = {}
    for case in cases:
        fields(case, ["id", "tier", "required", "forbidden"])
        key = case["id"]
        insist(type(key) is str and TOKEN.fullmatch(key) is not None, "invalid case id")
        insist(key not in result, "duplicate case id")
        tier = case["tier"]
        insist(type(tier) is str and tier in {"visible", "heldout"}, "invalid tier")
        required, forbidden = atoms(case["required"]), atoms(case["forbidden"])
        insist(required and forbidden and not (required & forbidden), "invalid criteria")
        result[key] = (tier, required, forbidden)
    insist(list(result) == sorted(result), "case ids not sorted")
    insist({x[0] for x in result.values()} == {"visible", "heldout"}, "empty tier")
    return result

def predictions(data, expected_suite, expected_candidate, expected_ids):
    obj = parse(data)
    fields(obj, ["schema", "suite_sha256", "candidate_sha256", "observations"])
    insist(obj["schema"] == "synthetic-prediction-v1", "unknown prediction schema")
    valid_hash(obj["suite_sha256"])
    valid_hash(obj["candidate_sha256"])
    insist(obj["suite_sha256"] == expected_suite, "suite identity mismatch")
    insist(obj["candidate_sha256"] == expected_candidate, "candidate identity mismatch")
    records = obj["observations"]
    insist(type(records) is list and len(records) <= MAX_CASES, "invalid observations count")
    result = {}
    for record in records:
        fields(record, ["id", "outcomes"])
        key = record["id"]
        insist(type(key) is str and TOKEN.fullmatch(key) is not None, "invalid prediction id")
        insist(key not in result, "duplicate prediction id")
        result[key] = atoms(record["outcomes"])
    insist(set(result) == set(expected_ids), "coverage mismatch")
    insist(list(result) == sorted(result), "prediction ids not sorted")
    return result

def evaluate(*, suite, baseline, candidate, trusted_suite_sha256,
             trusted_baseline_sha256, trusted_baseline_candidate_sha256,
             trusted_candidate_sha256, reviewer_candidate_evidence_sha256):
    """Pins are inputs owned outside the proposer. Caller must obtain and authenticate
    independently; this module neither creates nor validates reviewer authority."""
    try:
        for pin in (trusted_suite_sha256, trusted_baseline_sha256,
                    trusted_baseline_candidate_sha256, trusted_candidate_sha256,
                    reviewer_candidate_evidence_sha256):
            valid_hash(pin)
        for data, pin, tag in ((suite, trusted_suite_sha256, "suite"),
                               (baseline, trusted_baseline_sha256, "baseline"),
                               (candidate, reviewer_candidate_evidence_sha256, "candidate evidence")):
            insist(type(data) is bytes and 0 < len(data) <= MAX_BYTES, "invalid bytes/size")
            insist(digest_bytes(data) == pin, tag + " digest mismatch")
        cases = suite_cases(suite)
        old = predictions(baseline, trusted_suite_sha256, trusted_baseline_candidate_sha256, cases)
        new = predictions(candidate, trusted_suite_sha256, trusted_candidate_sha256, cases)
        def satisfies(case, observation):
            _, required, forbidden = case
            return required <= observation and not (forbidden & observation)
        old_ok = {key: satisfies(case, old[key]) for key, case in cases.items()}
        new_ok = {key: satisfies(case, new[key]) for key, case in cases.items()}
        # Baseline unable to meet a hard holdout is not a trusted reference for this gate.
        insist(all(old_ok[k] for k, case in cases.items() if case[0] == "heldout"),
               "baseline hard property not established")
        regression = sorted(k for k in cases if old_ok[k] and not new_ok[k])
        heldout_fail = sorted(k for k, case in cases.items() if case[0] == "heldout" and not new_ok[k])
        visible_ids = [k for k, case in cases.items() if case[0] == "visible"]
        return {"status": "FAIL" if regression or heldout_fail else "PASS",
                "visible_baseline": sum(old_ok[k] for k in visible_ids),
                "visible_candidate": sum(new_ok[k] for k in visible_ids),
                "visible_total": len(visible_ids),
                "regressions": regression, "heldout_failures": heldout_fail,
                "suite_sha256": trusted_suite_sha256,
                "baseline_sha256": trusted_baseline_sha256,
                "candidate_evidence_sha256": reviewer_candidate_evidence_sha256,
                "candidate_sha256": trusted_candidate_sha256,
                "scope": "synthetic evidence only; not authority or deployment approval"}
    except (Invalid, ValueError, UnicodeError, RecursionError, TypeError):
        return {"status": "UNVERIFIED", "reason":
                "malformed, incomplete, unauthenticated-by-pins or unsuitable evidence",
                "scope": "synthetic evidence only; not authority or deployment approval"}
