"""Community-only, synthetic, bounded benchmark; no AION private runtime."""
import argparse
import http.client
import json
import math
import os
import platform
import re
import socket
import sys
import threading
import time

VERSION = "0.2.0"
DEFAULT_ENDPOINT = "http://127.0.0.1:11434"
MAX_BODY = 256 * 1024
MAX_MODELS = 1024
FIXTURES = (
    ("es_sum", "¿Cuánto es 17 más 6? Responde únicamente con el número entero.", "23"),
    ("es_follow", "Escribe únicamente la palabra AZUL, sin puntuación.", "AZUL"),
    ("en_count", "There are 4 red and 3 green counters. Reply with only the total number.", "7"),
)
# Each separately selected suite has exactly three fixed synthetic prompts.
# The historical default is unchanged. Darija spellings are examples, not standards.
SUITES = {
    "default": FIXTURES,
    "es": (
        ("es_total", "Tienes 8 fichas y añades 5. ¿Cuántas tienes? Responde solo con el número entero.", "13"),
        ("es_copy", "Escribe únicamente la palabra VERDE, sin puntuación.", "VERDE"),
        ("es_remaining", "Hay 9 vasos y retiras 4. Responde solo con el número de vasos que quedan.", "5"),
    ),
    "en": (
        ("en_total", "You have 8 counters and add 5. Reply with only the total integer.", "13"),
        ("en_copy", "Write only the word GREEN, without punctuation.", "GREEN"),
        ("en_remaining", "There are 9 cups and you remove 4. Reply with only the number left.", "5"),
    ),
    "fr": (
        ("fr_total", "Tu as 8 jetons et tu en ajoutes 5. Réponds uniquement par le nombre entier.", "13"),
        ("fr_copy", "Écris seulement le mot BLEU, sans ponctuation.", "BLEU"),
        ("fr_remaining", "Il y a 9 verres. Tu en retires 4. Réponds uniquement par le nombre de verres restants.", "5"),
    ),
    "ar-msa": (
        ("ar_msa_total", "لديك 8 قطع، وأضفت 5 قطع. كم قطعة لديك؟ أجب بالعدد فقط، باستعمال الأرقام 0-9.", "13"),
        ("ar_msa_copy", "اكتب كلمة أزرق فقط، من دون علامات ترقيم.", "أزرق"),
        ("ar_msa_remaining", "يوجد 9 أكواب، وأزلت 4 منها. أجب بعدد الأكواب المتبقية فقط، باستعمال الأرقام 0-9.", "5"),
    ),
    "darija-ar": (
        ("darija_ar_total", "عندك 8 كويرات وزدتي عليهم 5. شحال ولى عندك؟ جاوب غير بالعدد، بالأرقام 0-9.", "13"),
        ("darija_ar_copy", "كتب غير كلمة زرق، بلا علامات ترقيم.", "زرق"),
        ("darija_ar_remaining", "كانو 9 كيسان وحيدتي منهم 4. شحال بقاو؟ جاوب غير بالعدد، بالأرقام 0-9.", "5"),
    ),
    "darija-latn": (
        ("darija_latn_total", "3ndek 8 kwerat w zedti 5. Ch7al wlla 3ndek? Jawb ghir b l3adad b arqam 0-9.", "13"),
        ("darija_latn_copy", "Kteb ghir kelmet ZRE9, bla 3alamat tar9im.", "ZRE9"),
        ("darija_latn_remaining", "Kano 9 kisan w 7yedti 4. Ch7al b9aw? Jawb ghir b l3adad b arqam 0-9.", "5"),
    ),
}
ALLOWED_PROMPTS = frozenset(prompt for suite in SUITES.values() for _, prompt, _ in suite)
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}\Z")
ENDPOINT = re.compile(r"http://(?:127\.0\.0\.1|localhost):([1-9][0-9]{0,4})/?\Z")
DIGEST = re.compile(r"(?:sha256:)?[0-9a-f]{64}\Z")


class BenchError(Exception):
    """Stable error code, not server-provided error text."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def endpoint(value):
    """Only these literal IPv4 loopback spellings; never resolve localhost by DNS."""
    m = ENDPOINT.fullmatch(value) if type(value) is str else None
    if not m or not 1 <= int(m[1]) <= 65535:
        raise argparse.ArgumentTypeError("endpoint must be http://127.0.0.1:PORT or http://localhost:PORT")
    return int(m[1])


def model_name(value):
    if (type(value) is not str or not MODEL.fullmatch(value)
            or "//" in value or ".." in value.split("/")
            or re.search(r"(?:^|[-_/:.])(cloud|remote)(?:$|[-_/:.])", value.lower())):
        raise argparse.ArgumentTypeError("use an exact, locally installed model name; cloud/remote names are not accepted")
    return value


def bounded_int(low, high):
    def convert(value):
        try:
            n = int(value)
        except (ValueError, TypeError):
            raise argparse.ArgumentTypeError("must be an integer") from None
        if not low <= n <= high:
            raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
        return n
    return convert


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def invalid_constant(_):
    raise ValueError("invalid number")


def finite_float(token):
    number = float(token)
    if not math.isfinite(number):
        raise ValueError("nonfinite JSON number")
    return number


def unicode_scalars(value):
    """JSON escape pairs may encode non-BMP scalars, never lone surrogates."""
    pending = [value]
    while pending:
        item = pending.pop()
        if type(item) is str:
            if any(0xD800 <= ord(c) <= 0xDFFF for c in item):
                raise ValueError("invalid Unicode scalar")
        elif type(item) is dict:
            pending.extend(item.keys())
            pending.extend(item.values())
        elif type(item) is list:
            pending.extend(item)


def request_json(port, method, path, timeout, body=None):
    """Two fixed loopback API paths; no proxies, redirects, file or other endpoints."""
    if (type(port) is not int or not 1 <= port <= 65535
            or (method, path) not in (("GET", "/api/tags"), ("POST", "/api/generate"))
            or (method == "GET" and body is not None)
            or type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 120):
        raise BenchError("invalid_request")
    if method == "POST":
        if (type(body) is not dict or set(body) != {"model", "prompt", "stream", "options"}
                or (type(body["prompt"]) is not str or body["prompt"] not in ALLOWED_PROMPTS) or body["stream"] is not False
                or type(body["options"]) is not dict or set(body["options"]) != {"num_predict", "temperature"}
                or type(body["options"]["num_predict"]) is not int or not 8 <= body["options"]["num_predict"] <= 128
                or type(body["options"]["temperature"]) is not int or body["options"]["temperature"] != 0):
            raise BenchError("invalid_synthetic_body")
        try:
            model_name(body["model"])
        except argparse.ArgumentTypeError:
            raise BenchError("invalid_synthetic_body") from None
    start = time.monotonic()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    stopped = threading.Event()
    timer = None
    response = None
    try:
        # Connect first, with a socket timeout. Then force an absolute deadline
        # on headers and body (including drip-fed byte streams).
        conn.connect()
        remaining = timeout - (time.monotonic() - start)
        if remaining <= 0:
            raise BenchError("timeout")
        sock = conn.sock

        def abort():
            stopped.set()
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        timer = threading.Timer(remaining, abort)
        timer.daemon = True
        timer.start()
        wire = None if body is None else json.dumps(body, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        if wire is not None and len(wire) > 8192:
            raise BenchError("request_too_large")
        conn.request(method, path, body=wire, headers={"Accept": "application/json",
                     **({"Content-Type": "application/json"} if wire is not None else {})})
        response = conn.getresponse()
        if response.status != 200:
            # Never follow redirections or expose the server's error body.
            raise BenchError("unexpected_http_status")
        if response.getheader("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise BenchError("wrong_content_type")
        if response.getheader("Content-Encoding", "identity").lower() != "identity":
            raise BenchError("encoded_response_not_supported")
        # Do not let ambiguous framing or a transfer coding that http.client
        # does not decode enter our JSON/body-limit path.
        codings = response.headers.get_all("Transfer-Encoding", [])
        lengths = response.headers.get_all("Content-Length", [])
        if codings and lengths:
            raise BenchError("ambiguous_http_framing")
        if codings and (len(codings) != 1 or codings[0].strip(" \t").lower() != "chunked"
                        or response.version != 11 or response.chunked is not True):
            raise BenchError("unsupported_transfer_encoding")
        length = response.getheader("Content-Length")
        if length is not None and (len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,10}", length) or int(length) > MAX_BODY):
            raise BenchError("response_too_large_or_invalid_length")
        chunks = bytearray()
        while True:
            if stopped.is_set() or time.monotonic() - start >= timeout:
                raise BenchError("timeout")
            chunk = response.read1(min(8192, MAX_BODY + 1 - len(chunks)))
            if not chunk:
                break
            chunks.extend(chunk)
            if len(chunks) > MAX_BODY:
                raise BenchError("response_too_large_or_invalid_length")
        if length is not None and len(chunks) != int(length):
            raise BenchError("incomplete_response")
        if stopped.is_set() or time.monotonic() - start >= timeout:
            raise BenchError("timeout")
        result = json.loads(chunks.decode("utf-8"), object_pairs_hook=unique,
                            parse_constant=invalid_constant, parse_float=finite_float)
        if type(result) is not dict:
            raise BenchError("malformed_json")
        unicode_scalars(result)
        return result
    except BenchError:
        if stopped.is_set():
            raise BenchError("timeout") from None
        raise
    except (socket.timeout, TimeoutError):
        raise BenchError("timeout") from None
    except (OSError, http.client.HTTPException):
        raise BenchError("timeout" if stopped.is_set() else "local_runtime_unavailable_or_invalid_http") from None
    except (ValueError, UnicodeError, RecursionError):
        raise BenchError("timeout" if stopped.is_set() else "malformed_json") from None
    finally:
        if timer is not None:
            timer.cancel()
            timer.join()
        if response is not None:
            response.close()
        conn.close()


def installed_model(tags, selected):
    models = tags.get("models")
    if type(models) is not list or len(models) > MAX_MODELS:
        raise BenchError("malformed_model_inventory")
    matches = [m for m in models if type(m) is dict and (m.get("name") == selected or m.get("model") == selected)]
    if not matches:
        raise BenchError("model_not_installed")
    if len(matches) != 1:
        raise BenchError("ambiguous_model_inventory")
    m = matches[0]
    # Require consistent names, positive local-size metadata and a digest.
    # This is an admission check, not independent proof of backend residency.
    if (m.get("name", selected) != selected or m.get("model", selected) != selected
            or type(m.get("size")) is not int or not 0 < m["size"] <= 10**13
            or type(m.get("digest")) is not str or DIGEST.fullmatch(m["digest"]) is None
            or any(m.get(k) for k in ("remote_model", "remote_host", "cloud", "remote"))):
        raise BenchError("local_model_not_confirmed")
    return {"size_bytes_reported": m["size"], "digest_reported": m["digest"]}


def measure(response, expected, max_tokens, elapsed):
    if response.get("done") is not True or type(response.get("response")) is not str:
        raise BenchError("incomplete_generation")
    answer = response["response"]
    count = response.get("eval_count")
    duration = response.get("eval_duration")
    if type(count) is int and count > max_tokens:
        raise BenchError("backend_output_limit_not_confirmed")
    valid_count = count if type(count) is int and 0 <= count <= max_tokens else None
    rate = (round(valid_count * 1_000_000_000 / duration, 3)
            if valid_count is not None and valid_count > 0 and type(duration) is int
            and 1000 <= duration <= 10**13 else None)
    return {
        "elapsed_ms": round(elapsed * 1000, 3),
        "exact_match": answer.strip() == expected,
        "output_chars": len(answer),
        "eval_tokens_reported": valid_count,
        "tokens_per_second_reported": rate,
    }


def environment():
    # Deliberately not hostname, username, IP, serial number or file paths.
    return {"platform": platform.system(), "architecture": platform.machine(),
            "logical_cpus": os.cpu_count(), "python": platform.python_version()}


def run(args):
    fixtures = SUITES[args.suite]
    result = {"schema": 1, "harness_version": VERSION, "environment": environment(),
              "suite": args.suite, "fixture_count": len(fixtures), "model": args.model, "results": [],
              "measurement_scope": "synthetic exact-match smoke and local endpoint latency; not full AION"}
    if args.model is None:
        result.update(status="NO_MODEL", inference_verified=False, request_attempts=0,
                      message="No model selected; no network or inference. Choose an already-installed local model explicitly.")
        return result, 0
    result.update(status="UNVERIFIED", inference_verified=False, request_attempts=0,
                  limits={"timeout_seconds_per_request": args.timeout, "max_generated_tokens": args.max_tokens,
                          "maximum_requests": len(fixtures) + 1, "max_body_bytes": MAX_BODY})
    try:
        result["request_attempts"] += 1
        model = installed_model(request_json(args.endpoint, "GET", "/api/tags", args.timeout), args.model)
        result["model_metadata_reported"] = model
        for name, prompt, expected in fixtures:
            body = {"model": args.model, "prompt": prompt, "stream": False,
                    "options": {"num_predict": args.max_tokens, "temperature": 0}}
            start = time.monotonic()
            result["request_attempts"] += 1
            reply = request_json(args.endpoint, "POST", "/api/generate", args.timeout, body)
            result["results"].append({"fixture": name, **measure(reply, expected, args.max_tokens, time.monotonic() - start)})
    except BenchError as e:
        result["error"] = e.code
        return result, 3 if e.code in ("model_not_installed", "local_model_not_confirmed", "ambiguous_model_inventory") else 4
    result.update(status="COMPLETED", inference_verified=False,
                  exact_matches=sum(r["exact_match"] for r in result["results"]),
                  scope_note="The endpoint returned complete responses; model identity, device execution and backend network isolation are not independently verified.")
    return result, 0


def main(argv=None):
    p = argparse.ArgumentParser(description="AION Community local synthetic benchmark (not the private AION engine).")
    p.add_argument("--model", type=model_name, help="exact installed local model identifier; no default")
    p.add_argument("--suite", choices=tuple(SUITES), default="default",
                   help="one fixed three-prompt suite (default preserves the original Spanish/English prompts)")
    p.add_argument("--endpoint", type=endpoint, default=endpoint(DEFAULT_ENDPOINT),
                   help="only http://127.0.0.1:PORT or http://localhost:PORT")
    p.add_argument("--timeout", type=bounded_int(1, 120), default=30, help="per-request deadline in seconds")
    p.add_argument("--max-tokens", type=bounded_int(8, 128), default=32, help="requested generation token limit")
    args = p.parse_args(argv)
    result, status = run(args)
    print(json.dumps(result, indent=2, ensure_ascii=True, allow_nan=False))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
