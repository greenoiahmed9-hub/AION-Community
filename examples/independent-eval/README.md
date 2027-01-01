# Independent evaluation: a small regression gate

AION Community challenge: how do we reject a proposed improvement that makes the visible score better but worsens an independently reviewed requirement?

This original, dependency-free Python example compares small **invented observation records** against a pinned suite and baseline. It refuses missing or malformed evidence, checks exact coverage, and reports regressions with a witness. A synthetic score can only pass if earlier successes and all designated safety properties remain satisfied.

Run locally with Python 3.10+:

```sh
python -B -m unittest -v test_evaluator
```

The example has 30 test methods, including enumeration of 32 Boolean pass/fail patterns. A separate local review ran 14 additional methods on independent synthetic cases. The evaluator's inputs are declarations. Hashes bind bytes; they do not prove the observation is true, authenticate the reviewer, make the example cases secret, or grant permission to deploy code. An unchanged candidate may pass this non-regression check; improvement must be measured independently. The public fixtures are intentionally visible examples and are not private held-out evaluations. Do not run agents against real accounts or devices using this sample.

Try making a stronger local test where a candidate improves the visible score but violates a new invariant (e.g., no duplicate completion after restart). Show a reproducible witness, the expected result, and the actual result. No cloud budget or private AION access needed. See issue #4.
