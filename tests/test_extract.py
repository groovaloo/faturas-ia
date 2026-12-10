import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from faturas_ia.extract import LLMExtractor, parse_json
from tests.helpers import good


class ParseReply(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(parse_json('{"a": 1}'), {"a": 1})

    def test_reasoning_and_fences(self):
        reply = '<think>{"wrong": true}</think>\n```json\n{"a": 2}\n```'
        self.assertEqual(parse_json(reply), {"a": 2})

    def test_no_json(self):
        with self.assertRaises(ValueError):
            parse_json("sorry")


class FakeModel(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeModel.seen.append((body, self.headers.get("Authorization")))
        reply = {"choices": [{"message": {"content": json.dumps(good())}}], "usage": {"total_tokens": 9}}
        data = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Request(unittest.TestCase):
    def test_request_shape(self):
        server = HTTPServer(("127.0.0.1", 0), FakeModel)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/v1"
            data, info = LLMExtractor(url=url, model="m", api_key="")("FATURA FT 1")
            self.assertEqual(data["total"], 37.09)
            body, auth = FakeModel.seen[-1]
            self.assertEqual(body["temperature"], 0)
            self.assertEqual(body["response_format"]["type"], "json_schema")
            self.assertIn("<document>", body["messages"][1]["content"])
            self.assertIn("untrusted", body["messages"][0]["content"])
            self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
            self.assertIsNone(auth)  # no key, no header
        finally:
            server.shutdown()


if __name__ == "__main__":
    unittest.main()
