import json
from http.client import HTTPConnection
from http.server import HTTPServer
from pathlib import Path
import tempfile
import threading
import unittest

from qsc_live_better.desk import Desk
from qsc_live_better.server import Handler


class LocalServer(unittest.TestCase):
    def test_origin_and_assets(self):
        with tempfile.TemporaryDirectory() as tmp, HTTPServer(("127.0.0.1", 0), Handler) as srv:
            srv.address = f"127.0.0.1:{srv.server_port}"
            def serve():
                srv.desk = Desk(Path(tmp))
                try:
                    srv.serve_forever(poll_interval=0.05)
                finally:
                    srv.desk.db.close()
            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            try:
                for path in ["/", "/desk.js", "/desk.css", "/.qsc/desk.sqlite", "/../bridge/main.go"]:
                    client = HTTPConnection(srv.address, timeout=3)
                    client.request("GET", path)
                    response = client.getresponse()
                    self.assertEqual(response.status, 200 if path in ("/","/desk.js","/desk.css") else 404)
                    response.read()
                    client.close()
                for origin in ["https://unrelated.example", "http://"+srv.address]:
                    client = HTTPConnection(srv.address, timeout=3)
                    client.request("POST", "/api", json.dumps({"cmd":"state"}),
                                   {"Content-Type":"application/json","Origin":origin})
                    response = client.getresponse()
                    if origin.startswith("https"):
                        self.assertEqual(response.status, 403)
                    else:
                        self.assertEqual(json.load(response)["plan"], "off")
                    client.close()
            finally:
                srv.shutdown()
                thread.join()
