# Contributing to the local model benchmark

This sample exists so community developers can test and improve one small, measurable piece without the private AION runtime.

1. Work locally in a separate branch or a fork. Keep the scope of changes small. Do not introduce the private core, credentials, owner features, actual conversations, customer records or external APIs.
2. First run `python3 bench.py` and `python3 -B -m unittest -v test_bench test_transport`. Record the exact commit, OS and Python version, command and observed results. Passing fake HTTP fixtures only proves the client/contract, not inference.
3. For an actual model test, use an already-installed local model with its approved license and a trusted offline/egress-controlled runtime. Record runtime version, exact model/tag and digest when available, quantization, RAM, CPU/GPU and VRAM if applicable, and whether acceleration was actually confirmed. State whether timing is cold-start or warm; run comparable repeated trials (the provided sample is one three-prompt run). Include failures, timeouts, memory pressure and limitations.
4. Share the JSON report only after checking it contains no confidential model identifier or other sensitive information. Do not upload generated private responses, server logs, passwords, API keys, personal data or production files. Use synthetic fixtures only. Do not silently use hosted inference or incur costs.
5. For a PR, describe the issue, baseline and expected behavior, exact commands, reproducible tests (including negative controls), hardware/resource bounds and license compatibility. Changes in reported metrics or success criteria need clear evidence. Distinguish a prototype, an isolated test, physical device verification, and integrated production.
6. Never run unreviewed submitted code on a personal production computer. Use an isolated test environment; the client is not an OS sandbox for arbitrary third-party code or a security certificate for the local backend. Report security issues through the project's responsible disclosure process without public exploit details.

Potential starter work: Windows/macOS compatibility; robust runtime metrics; memory admission based on verified local observations; benign synthetic multilingual cases; accessibility and understandable documentation. Avoid claims of universal capability or automatic self-improvement.

The original Python source code for this sample is covered by the scope-specific [MIT license](../../LICENSE). Private code, data, third-party assets and model weights are excluded.
