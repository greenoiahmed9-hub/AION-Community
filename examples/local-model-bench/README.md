# AION Community — Local Model Benchmark (independent sample)

**Try a local model on your own machine and contribute reproducible evidence.** This new standalone example is not the private AION engine, an autonomous agent, or a full reasoning benchmark. Nothing in it accesses AION private source, memory, credentials, admin functions or production data.

## Start here (no model, no network)

Python 3 standard library only. The reference run used Linux and Python 3.12.16; Windows, macOS and physical model workloads still need contributor verification. No package installation is required for this harness.

```sh
python3 bench.py
python3 -B -m unittest -v test_bench test_transport
```

On Windows, if the Python launcher is installed, use `py -3` instead of `python3`. The no-model mode prints a small JSON status report and never connects anywhere. The tests use fake HTTP and raw TCP responses bound only to loopback, including malformed framing and JSON; they do not prove any model can run.

## Benchmark an already-installed model

Start your **own trusted local** Ollama-compatible runtime separately, using a local model appropriate for your computer. The harness does not install a runtime, choose a model, download model weights, issue pull commands, or expose a server to the network. The model name must match the runtime's installed inventory exactly (including the tag). Choose your own actual model; MODEL:TAG below is a placeholder, not a model recommendation.

```sh
python3 bench.py --model MODEL:TAG --endpoint http://127.0.0.1:11434 --timeout 60 --max-tokens 64
```

Use only an IPv4 loopback endpoint: `http://127.0.0.1:PORT` or `http://localhost:PORT` (internally forced to literal 127.0.0.1, without DNS lookup for localhost). Remote URLs, proxies, HTTPS URLs, redirects and alternate API paths are not supported. Responses with conflicting HTTP length/transfer framing, unsupported transfer codings, nonfinite JSON values or invalid Unicode scalars are rejected. The first request checks the installed model list, requiring consistent local name, positive size and digest metadata; known cloud/remote names and remote metadata are refused. This is a conservative compatibility gate, **not an attestation of where inference actually executes**.

Select exactly one fixed three-prompt suite with `--suite`. The default is unchanged from v0.1.1: the original small Spanish arithmetic, Spanish instruction-following and English counting prompts. Additional suites use short arithmetic and copying tasks in one language/script.

| Suite | Fixed synthetic examples |
| --- | --- |
| `default` | Historical Spanish/English mix (unchanged) |
| `es` | Spanish |
| `en` | English |
| `fr` | French |
| `ar-msa` | Modern Standard Arabic (Arabic script) |
| `darija-ar` | Moroccan Darija (Arabic script, draft) |
| `darija-latn` | Moroccan Darija (Latin script/Arabizi, draft) |

```sh
python3 bench.py --suite darija-ar
python3 bench.py --suite fr --model MODEL:TAG --endpoint http://127.0.0.1:11434
```

The first command remains in no-model mode. Each selected suite has the same maximum of four requests per run (one inventory plus three prompts); there is deliberately no "all suites" run or custom prompt option. Arabic arithmetic cases explicitly request ASCII digits 0–9 to avoid scoring a different numeral script as a reasoning failure. Exact-match scoring strips surrounding whitespace but is otherwise literal. Darija spelling and Arabizi are not standardized, and the draft Arabic/Darija prompts need native-speaker review before making language-quality claims. Copying an indicated word is not a test of spelling competence or translation.

The tool requests non-streamed generation with temperature zero and a bounded token count. The output includes:

- Model identifier and size/digest **reported by the runtime**, if accepted.
- Selected suite and stable fixture identifiers; each prompt's end-to-end loopback response time in milliseconds and exact-match result.
- Runtime-reported evaluation token counts and rate where valid metadata exists; missing values are null, not estimates.
- Coarse hardware context (OS, architecture, logical CPUs, Python version), not hostname, IP, username or file paths.

No raw generated text is exported. A completed response is recorded as `COMPLETED`; independent inference verification remains false. Three short matches are not general intelligence, multilingual fluency, long-context reasoning, or evidence that full AION is running.

### Limits and safety

- At most four requests per run (one model inventory, three prompts); 1–120 second absolute deadline **per request** (30 seconds default), with a maximum response body of 256 KiB. Requested generation limit 8–128 tokens (32 default); if reported tokens exceed the request, or the reply is incomplete, the run stops as unverified. A backend can ignore limits or continue computing after timeout; this client cannot prove remote cancellation.
- Only fixed synthetic prompts, no arbitrary prompts, file upload, shell execution, knowledge retrieval, tools, images, or external provider APIs. The client itself sends HTTP only to loopback; **a local backend could still contact external services**. Use a trusted local-only backend and an offline/egress-controlled environment if confidentiality matters. Do not select any cloud-connected model. Do not expose the port on a public interface.
- Requests may cause the already-running backend to load model weights, use significant RAM/VRAM/CPU, and create its own caches/logs. Stop other heavy work if needed, not security software. The harness does not change model settings on disk or measure GPU usage. A modest machine should start with the smallest model it already supports; contributors choose model/hardware at their own discretion and report scarcity, thermal effects, failures or throttling rather than forcing memory use.
- No additional paid service is required by the harness. Local electricity and existing hardware/runtime requirements still apply. 
- Exit code 0: no-model report or completed synthetic endpoint replies; 2: invalid CLI arguments; 3: model absent/uncertain; 4: response/connection/protocol/time limit failure. Failures are not silently replaced by another model.

## Contribute

See [CONTRIBUTING.md](CONTRIBUTING.md) for a reproducibility checklist.

### En español

Este banco autónomo y público permite comparar pequeñas pruebas de un modelo **ya instalado localmente** sin compartir el núcleo privado de AION. No descarga modelos ni utiliza servicios externos: solo acepta `127.0.0.1` (o localhost convertido a esa dirección). El runtime local debe ser de confianza y estar configurado sin nube; el banco no demuestra dónde se ejecuta realmente la inferencia. Sin indicar modelo, funciona en modo `NO_MODEL` sin conexiones. Las respuestas y métricas sintéticas no acreditan razonamiento general, agentes autónomos ni AION completo. Envía resultados, limitaciones y mejoras reproducibles mediante una PR, nunca secretos ni datos reales. Con `--suite` puedes seleccionar español, inglés, francés, árabe estándar o darija marroquí en escritura árabe o alfabeto latino/Arabizi. Tres ejercicios de coincidencia exacta por ejecución no demuestran fluidez ni validan una variante dialectal; las muestras de árabe/darija necesitan revisión humana nativa.

## Status and licensing

Original standalone public multilingual sample v0.2.0, based on the public v0.1.1 sample and separate from private AION. The same three original Python files are covered by the scope-specific [MIT license](../../LICENSE). No permission for unreleased private code, third-party assets or model weights is inferred. This release passed 41/41 localhost fixture tests (the original 33 plus eight new multilingual test methods, including all seven suite selections); an independent reviewer reproduced 41/41 and passed 24 additional controls. No actual model or physical GPU was used; real model benchmarks and native-speaker validation remain community tasks.
