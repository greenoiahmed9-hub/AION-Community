"""Raw HTTP framing and strict JSON regression checks; loopback fake only."""
from contextlib import contextmanager
import socketserver
import threading
import unittest

import bench

BODY = b'{"ok":true}'


def message(headers, body=BODY, version=b"HTTP/1.1"):
    return version+b" 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\n"+b"".join(headers)+b"\r\n"+body


def chunked(body=BODY):
    chunks = [body[:4], body[4:]]
    return b"".join(f"{len(x):X}".encode()+b"\r\n"+x+b"\r\n" for x in chunks if x)+b"0\r\n\r\n"


@contextmanager
def raw_local(wire):
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.settimeout(1)
            incoming=bytearray()
            try:
                while b"\r\n\r\n" not in incoming and len(incoming)<8192:
                    chunk=self.request.recv(1024)
                    if not chunk:
                        return
                    incoming.extend(chunk)
                self.request.sendall(wire)
            except OSError:
                pass

    with socketserver.TCPServer(("127.0.0.1",0),Handler) as server:
        t=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.01},daemon=True)
        t.start()
        try:
            yield server.server_address[1]
        finally:
            server.shutdown()
            t.join(2)


def request(wire):
    with raw_local(wire) as port:
        return bench.request_json(port,"GET","/api/tags",1)


def length_header(body):
    return b"Content-Length: "+str(len(body)).encode()+b"\r\n"


class StrictTransport(unittest.TestCase):
    def assert_rejected(self,wire,code):
        with self.assertRaises(bench.BenchError) as e:
            request(wire)
        self.assertEqual(e.exception.code,code)

    def test_te_cl_conflict_even_when_lengths_match(self):
        for te in (b"chunked",b"gzip",b""):
            data=chunked() if te==b"chunked" else BODY
            with self.subTest(te=te):
                self.assert_rejected(message([b"Transfer-Encoding: "+te+b"\r\n",length_header(BODY)],data),
                                     "ambiguous_http_framing")

    def test_unsupported_transfer_encoding(self):
        for te in (b"gzip",b"identity",b"compress",b"",b"chunked, gzip",b"gzip, chunked",
                   b"chunked, chunked",b"chunked;foo=1",b"chunked\r\n\tmore"):
            with self.subTest(te=te):
                self.assert_rejected(message([b"Transfer-Encoding: "+te+b"\r\n"],BODY),
                                     "unsupported_transfer_encoding")

    def test_duplicate_transfer_encoding(self):
        self.assert_rejected(message([b"Transfer-Encoding: chunked\r\n",b"Transfer-Encoding: chunked\r\n"],chunked()),
                             "unsupported_transfer_encoding")

    def test_http10_chunked_rejected(self):
        self.assert_rejected(message([b"Transfer-Encoding: chunked\r\n"],chunked(),b"HTTP/1.0"),
                             "unsupported_transfer_encoding")

    def test_valid_single_chunked(self):
        for te in (b"chunked",b"Chunked"):
            with self.subTest(te=te):
                self.assertEqual(request(message([b"Transfer-Encoding: "+te+b"\r\n"],chunked())),{"ok":True})

    def test_valid_content_length(self):
        self.assertEqual(request(message([length_header(BODY)])),{"ok":True})

    def test_valid_close_delimited_http(self):
        self.assertEqual(request(message([])),{"ok":True})

    def test_duplicate_content_length(self):
        self.assert_rejected(message([length_header(BODY),length_header(BODY)]),
                             "response_too_large_or_invalid_length")

    def test_truncated_content_length(self):
        self.assert_rejected(message([b"Content-Length: 99\r\n"]),
                             "incomplete_response")

    def test_oversized_close_delimited_response(self):
        self.assert_rejected(message([],b" "*(bench.MAX_BODY+1)),
                             "response_too_large_or_invalid_length")

    def test_content_encoding_gzip(self):
        self.assert_rejected(message([b"Content-Encoding: gzip\r\n",length_header(BODY)]),
                             "encoded_response_not_supported")

    def test_wrong_mime(self):
        wire=message([length_header(BODY)]).replace(b"application/json",b"text/html")
        self.assert_rejected(wire,"wrong_content_type")

    def test_nonfinite_json_number_overflow(self):
        for body in (b'{"extra":1e9999}',b'{"extra":{"v":-1e9999}}',b'{"extra":[1e309]}'):
            with self.subTest(body=body):
                self.assert_rejected(message([length_header(body)],body),"malformed_json")

    def test_literal_nonfinite_json(self):
        for value in (b"Infinity",b"-Infinity",b"NaN"):
            body=b'{"extra":'+value+b'}'
            with self.subTest(value=value):
                self.assert_rejected(message([length_header(body)],body),"malformed_json")

    def test_finite_json_float_preserved(self):
        body=b'{"finite":1.25e2,"nested":[-2.5]}'
        self.assertEqual(request(message([length_header(body)],body)),{"finite":125.0,"nested":[-2.5]})

    def test_lone_surrogate_keys_values_and_arrays(self):
        for body in (b'{"bad":"\\ud800"}',b'{"\\udfff":1}',b'{"nested":["\\udc00"]}'):
            with self.subTest(body=body):
                self.assert_rejected(message([length_header(body)],body),"malformed_json")

    def test_valid_surrogate_pair_and_utf8_scalar(self):
        body=b'{"pair":"\\ud83d\\ude00","native":"'+chr(0x1F600).encode()+b'"}'
        self.assertEqual(request(message([length_header(body)],body)),{"pair":chr(0x1F600),"native":chr(0x1F600)})

    def test_nested_duplicate_keys(self):
        body=b'{"outer":{"same":1,"same":2}}'
        self.assert_rejected(message([length_header(body)],body),"malformed_json")


if __name__=="__main__":
    unittest.main(verbosity=2)
