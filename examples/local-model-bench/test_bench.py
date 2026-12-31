"""Offline fixture tests against a fake loopback API, never a real model."""
from contextlib import contextmanager, redirect_stdout, redirect_stderr
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

import bench

MODEL = "fixture:local"
D = "a"*64
TAGS = {"models":[{"name":MODEL,"model":MODEL,"size":123456,"digest":D}]}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send_json(self,d):
        wire=json.dumps(d).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(wire)))
        self.end_headers()
        self.wfile.write(wire)

    def do_GET(self):
        self.server.calls.append(("GET",self.path,None))
        mode=self.server.mode
        if mode=="redirect":
            self.send_response(302)
            self.send_header("Location","http://example.invalid:9999/private")
            self.end_headers()
        elif mode=="huge":
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(bench.MAX_BODY+1))
            self.end_headers()
        elif mode=="duplicate":
            wire=b'{"models":[],"models":[]}'
            self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(wire)));self.end_headers();self.wfile.write(wire)
        elif mode=="slow_headers":
            time.sleep(.8)
            try:self.send_json(TAGS)
            except OSError:pass
        elif mode=="slow_body":
            wire=json.dumps(TAGS).encode()
            self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(wire)));self.end_headers()
            try:
                for x in wire:
                    self.wfile.write(bytes([x]));self.wfile.flush();time.sleep(.02)
            except OSError:pass
        elif mode=="not_installed":
            self.send_json({"models":[]})
        elif mode=="cloud_metadata":
            self.send_json({"models":[{**TAGS["models"][0],"remote_host":"https://example.invalid"}]})
        elif mode=="unknown_size":
            self.send_json({"models":[{k:v for k,v in TAGS["models"][0].items() if k!="size"}]})
        elif mode=="ambiguous":
            self.send_json({"models":TAGS["models"]*2})
        else:
            self.send_json(TAGS)

    def do_POST(self):
        n=int(self.headers.get("Content-Length","0"))
        body=json.loads(self.rfile.read(n))
        self.server.calls.append(("POST",self.path,body))
        expected=next((x for suite in bench.SUITES.values() for _,p,x in suite if p==body.get("prompt")),"?")
        mode=self.server.mode
        data={"done":True,"response":expected,"eval_count":2,"eval_duration":1_000_000_000}
        if mode=="missing_rate":
            del data["eval_count"];del data["eval_duration"]
        elif mode=="bad_metrics":
            data["eval_count"]=True
            data["eval_duration"]="1000000000"
        elif mode=="over_tokens":
            data["eval_count"]=999
        elif mode=="incomplete":
            data["done"]=False
        elif mode=="wrong":
            data["response"]="not_a_correct_answer"
        self.send_json(data)


@contextmanager
def local(mode="ok"):
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    server.daemon_threads=True
    server.calls=[]
    server.mode=mode
    t=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.02},daemon=True)
    t.start()
    try:yield server
    finally:
        server.shutdown();server.server_close();t.join(2)


def cli(*args):
    out=io.StringIO();err=io.StringIO()
    with redirect_stdout(out),redirect_stderr(err):
        code=bench.main(list(args))
    return code,json.loads(out.getvalue())


class CommunityBench(unittest.TestCase):
    def test_no_model_never_connects(self):
        with patch("bench.request_json",side_effect=AssertionError("network not allowed")):
            code,data=cli()
        self.assertEqual((code,data["status"],data["request_attempts"]),(0,"NO_MODEL",0))
        self.assertFalse(data["inference_verified"])

    def test_actual_entrypoint(self):
        proc=subprocess.run([sys.executable,"-B","bench.py"],capture_output=True,text=True,timeout=5)
        self.assertEqual(proc.returncode,0)
        self.assertEqual(json.loads(proc.stdout)["status"],"NO_MODEL")

    def test_nonloopback_rejected(self):
        attacks=("http://example.invalid:11434","http://127.0.0.1.example.invalid:11434",
                 "http://127.0.0.1@evil.invalid:11434","http://user@127.0.0.1:11434",
                 "http://0.0.0.0:11434","http://192.0.2.1:11434","https://127.0.0.1:11434",
                 "http://127.1:11434","http://2130706433:11434","http://[::1]:11434",
                 "http://127.0.0.1:11434/api/generate","http://localhost:11434?x=1",
                 "http://localhost:11434#x","http://localhost:0","http://localhost:65536",
                 "http://localhost:11434/%2e%2e")
        with patch("bench.request_json",side_effect=AssertionError("must fail before network")):
            for endpoint in attacks:
                with self.subTest(endpoint=endpoint),redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as e:
                        bench.main(["--model",MODEL,"--endpoint",endpoint])
                    self.assertEqual(e.exception.code,2)

    def test_cloud_model_names_rejected(self):
        for name in ("fixture-cloud:latest","fixture:cloud","provider/remote:model","http://example.invalid/model"):
            with self.subTest(name=name),redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    bench.main(["--model",name])

    def test_local_benchmark_exact_and_proxy_ignored(self):
        with local() as s, patch.dict(os.environ,{"http_proxy":"http://example.invalid:8888","HTTP_PROXY":"http://example.invalid:8888"}), patch("socket.getaddrinfo",wraps=socket.getaddrinfo) as dns:
            code,data=cli("--model",MODEL,"--endpoint",f"http://localhost:{s.server_port}")
            self.assertEqual((code,data["status"],data["exact_matches"],data["request_attempts"]),(0,"COMPLETED",3,4))
            self.assertFalse(data["inference_verified"])
            self.assertEqual([x[:2] for x in s.calls],[("GET","/api/tags")]+[("POST","/api/generate")]*3)
            for x in s.calls[1:]:
                self.assertEqual(x[2]["model"],MODEL);self.assertFalse(x[2]["stream"]);self.assertEqual(x[2]["options"]["num_predict"],32)
            self.assertTrue(all(call.args[0]=="127.0.0.1" for call in dns.call_args_list))
            self.assertTrue(all(x["tokens_per_second_reported"]==2 for x in data["results"]))
            self.assertTrue(all("response" not in x for x in data["results"]))

    def test_absence_does_not_download(self):
        with local("not_installed") as s:
            code,data=cli("--model",MODEL,"--endpoint",f"http://127.0.0.1:{s.server_port}")
            self.assertEqual((code,data["error"]),(3,"model_not_installed"))
            self.assertEqual(s.calls,[("GET","/api/tags",None)])

    def test_remote_or_uncertain_model_metadata(self):
        for mode,expected in (("cloud_metadata","local_model_not_confirmed"),("unknown_size","local_model_not_confirmed"),("ambiguous","ambiguous_model_inventory")):
            with self.subTest(mode=mode),local(mode) as s:
                code,data=cli("--model",MODEL,"--endpoint",f"http://127.0.0.1:{s.server_port}")
                self.assertEqual((code,data["error"]),(3,expected));self.assertEqual(len(s.calls),1)

    def test_redirect_not_followed(self):
        with local("redirect") as s, patch("socket.getaddrinfo",wraps=socket.getaddrinfo) as dns:
            code,data=cli("--model",MODEL,"--endpoint",f"http://127.0.0.1:{s.server_port}")
            self.assertEqual((code,data["error"]),(4,"unexpected_http_status"))
            self.assertEqual(len(s.calls),1)
            self.assertTrue(all(call.args[0]=="127.0.0.1" for call in dns.call_args_list))

    def test_response_body_limit(self):
        with local("huge") as s:
            code,data=cli("--model",MODEL,"--endpoint",f"http://127.0.0.1:{s.server_port}")
            self.assertEqual((code,data["error"]),(4,"response_too_large_or_invalid_length"))

    def test_duplicate_json_rejected(self):
        with local("duplicate") as s:
            code,data=cli("--model",MODEL,"--endpoint",f"http://127.0.0.1:{s.server_port}")
            self.assertEqual((code,data["error"]),(4,"malformed_json"))

    def test_absolute_deadline_headers_and_drip_body(self):
        for mode in ("slow_headers","slow_body"):
            with self.subTest(mode=mode),local(mode) as s:
                start=time.monotonic()
                with self.assertRaises(bench.BenchError) as e:
                    bench.request_json(s.server_port,"GET","/api/tags",.18)
                self.assertEqual(e.exception.code,"timeout")
                self.assertLess(time.monotonic()-start,.75)

    def test_token_metrics_are_not_invented(self):
        with local("missing_rate") as s:
            code,data=cli("--model",MODEL,"--endpoint",f"http://127.0.0.1:{s.server_port}")
            self.assertEqual(code,0)
            self.assertTrue(all(x["eval_tokens_reported"] is None and x["tokens_per_second_reported"] is None for x in data["results"]))

    def test_backend_ignores_limit_or_incomplete(self):
        for mode,expected in (("over_tokens","backend_output_limit_not_confirmed"),("incomplete","incomplete_generation")):
            with self.subTest(mode=mode),local(mode) as s:
                code,data=cli("--model",MODEL,"--endpoint",f"http://127.0.0.1:{s.server_port}")
                self.assertEqual((code,data["error"]),(4,expected))
                self.assertEqual(len(s.calls),2)

    def test_wrong_answers_stay_wrong(self):
        with local("wrong") as s:
            code,data=cli("--model",MODEL,"--endpoint",f"http://127.0.0.1:{s.server_port}")
            self.assertEqual((code,data["exact_matches"]),(0,0))
            self.assertNotIn("not_a_correct_answer",json.dumps(data))

    def test_limits_and_paths_rejected_before_connection(self):
        with patch("bench.http.client.HTTPConnection",side_effect=AssertionError("must not connect")):
            for method,path,body in (("POST","/api/pull",{}),("GET","/api/tags",{}),("POST","/api/generate",{"prompt":"private data"}),("GET","http://example.invalid/",None)):
                with self.subTest(method=method,path=path),self.assertRaises(bench.BenchError):
                    bench.request_json(11434,method,path,1,body)
        for args in (["--timeout","0"],["--timeout","121"],["--max-tokens","129"]):
            with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                bench.main(args)


class MultilingualSuites(unittest.TestCase):
    def test_exact_default_unchanged(self):
        expected=(
            ("es_sum","¿Cuánto es 17 más 6? Responde únicamente con el número entero.","23"),
            ("es_follow","Escribe únicamente la palabra AZUL, sin puntuación.","AZUL"),
            ("en_count","There are 4 red and 3 green counters. Reply with only the total number.","7"),
        )
        self.assertEqual(bench.FIXTURES,expected)
        self.assertEqual(bench.SUITES["default"],expected)
        with local() as s:
            code,data=cli("--model",MODEL,"--endpoint",f"http://127.0.0.1:{s.server_port}")
            self.assertEqual((code,data["suite"],data["fixture_count"],data["request_attempts"]),
                             (0,"default",3,4))
            self.assertEqual(tuple(x[2]["prompt"] for x in s.calls[1:]),tuple(x[1] for x in expected))

    def test_suite_inventory_fixed_and_unique(self):
        self.assertEqual(set(bench.SUITES),{"default","es","en","fr","ar-msa","darija-ar","darija-latn"})
        entries=[x for suite in bench.SUITES.values() for x in suite]
        self.assertEqual(len(entries),21)
        self.assertEqual(len({x[0] for x in entries}),21)
        self.assertEqual(len(bench.ALLOWED_PROMPTS),21)
        self.assertTrue(all(len(suite)==3 for suite in bench.SUITES.values()))

    def test_each_suite_exact_four_requests(self):
        for suite,fixtures in bench.SUITES.items():
            with self.subTest(suite=suite),local() as s:
                code,data=cli("--suite",suite,"--model",MODEL,"--endpoint",f"http://localhost:{s.server_port}")
                self.assertEqual((code,data["suite"],data["fixture_count"],data["status"],data["exact_matches"],data["request_attempts"]),
                                 (0,suite,3,"COMPLETED",3,4))
                self.assertEqual(data["limits"]["maximum_requests"],4)
                self.assertEqual([x[:2] for x in s.calls],[("GET","/api/tags")]+[("POST","/api/generate")]*3)
                self.assertEqual([x[2]["prompt"] for x in s.calls[1:]],[x[1] for x in fixtures])
                self.assertEqual([x["fixture"] for x in data["results"]],[x[0] for x in fixtures])
                self.assertFalse(data["inference_verified"])
                self.assertTrue(all("response" not in x and "prompt" not in x for x in data["results"]))

    def test_all_no_model_suites_zero_requests(self):
        with patch("bench.request_json",side_effect=AssertionError("network not allowed")):
            for suite in bench.SUITES:
                with self.subTest(suite=suite):
                    code,data=cli("--suite",suite)
                    self.assertEqual((code,data["suite"],data["status"],data["fixture_count"],data["request_attempts"]),
                                     (0,suite,"NO_MODEL",3,0))
                    self.assertEqual(data["results"],[])

    def test_invalid_suite_and_arbitrary_prompt_refused(self):
        with patch("bench.request_json",side_effect=AssertionError("network not allowed")),redirect_stderr(io.StringIO()):
            for args in (["--suite","all","--model",MODEL],["--suite","es","--prompt","datos de ejemplo"]):
                with self.subTest(args=args),self.assertRaises(SystemExit) as e:
                    bench.main(args)
                self.assertEqual(e.exception.code,2)
        body={"model":MODEL,"prompt":"نص غير مصرح به","stream":False,"options":{"num_predict":32,"temperature":0}}
        with patch("bench.http.client.HTTPConnection",side_effect=AssertionError("must not connect")),self.assertRaises(bench.BenchError) as e:
            bench.request_json(11434,"POST","/api/generate",1,body)
        self.assertEqual(e.exception.code,"invalid_synthetic_body")

    def test_arabic_unicode_answers_not_exported(self):
        for suite,word in (("ar-msa","أزرق"),("darija-ar","زرق"),("darija-latn","ZRE9"),("fr","BLEU")):
            with self.subTest(suite=suite),local() as s:
                code,data=cli("--suite",suite,"--model",MODEL,"--endpoint",f"http://127.0.0.1:{s.server_port}")
                self.assertEqual((code,data["exact_matches"]),(0,3))
                self.assertNotIn(word,json.dumps(data,ensure_ascii=False))
                self.assertTrue(any(word in x[2]["prompt"] for x in s.calls[1:]))

    def test_bad_metadata_remains_null_in_nondefault_suite(self):
        with local("bad_metrics") as s:
            code,data=cli("--suite","ar-msa","--model",MODEL,"--endpoint",f"http://127.0.0.1:{s.server_port}")
            self.assertEqual((code,data["suite"],data["request_attempts"]),(0,"ar-msa",4))
            self.assertTrue(all(x["eval_tokens_reported"] is None and x["tokens_per_second_reported"] is None for x in data["results"]))

    def test_unavailable_model_nondefault_stops_after_inventory(self):
        with local("not_installed") as s:
            code,data=cli("--suite","darija-latn","--model",MODEL,"--endpoint",f"http://127.0.0.1:{s.server_port}")
            self.assertEqual((code,data["suite"],data["error"],data["request_attempts"]),(3,"darija-latn","model_not_installed",1))
            self.assertEqual(s.calls,[("GET","/api/tags",None)])


if __name__=="__main__":
    unittest.main(verbosity=2)
