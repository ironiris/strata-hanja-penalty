import importlib.util
import json
import os
import socket
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("proxy", Path(__file__).with_name("proxy.py"))
proxy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proxy)


class Response:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        import io
        return io.BytesIO(json.dumps(self.value).encode())

    def __exit__(self, *args):
        return False


class FindVocabTests(unittest.TestCase):
    def test_explicit_path_wins(self):
        with mock.patch.dict(os.environ, {"LLM_SERVER_TOKENIZER_VOCAB": "/tmp/model/vocab.json"}, clear=True):
            self.assertEqual(proxy.find_vocab(), Path("/tmp/model/vocab.json"))

    def test_new_environment_name_takes_precedence(self):
        with mock.patch.dict(os.environ, {"LLM_SERVER_HOST": "new", "STRATA_HOST": "old"}, clear=True):
            self.assertEqual(proxy.env_value("LLM_SERVER_HOST", "STRATA_HOST"), "new")

    def test_old_environment_name_remains_supported(self):
        with mock.patch.dict(os.environ, {"STRATA_TOKENIZER_VOCAB": "/tmp/old/vocab.json"}, clear=True):
            self.assertEqual(proxy.find_vocab(), Path("/tmp/old/vocab.json"))

    def test_matching_strata_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            install = root / "strata" / "install"
            install.mkdir(parents=True)
            tokenizer = root / "tokenizer"
            tokenizer.mkdir()
            (tokenizer / "vocab.json").write_text("{}")
            (install / "strata-test.json").write_text(json.dumps({
                "model_name": "real-model", "aliases": ["alias"], "tokenizer": str(tokenizer),
            }))
            with mock.patch.dict(os.environ, {"XDG_DATA_HOME": tmp}, clear=True), \
                    mock.patch.object(proxy, "UPSTREAM", ("127.0.0.1", 8070)), \
                    mock.patch("urllib.request.urlopen", return_value=Response({"data": [{"id": "alias"}]})):
                self.assertEqual(proxy.find_vocab(), (tokenizer / "vocab.json").resolve())

    def test_remote_requires_explicit_path(self):
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(proxy, "UPSTREAM", ("192.0.2.1", 8000)):
            with self.assertRaisesRegex(RuntimeError, "set LLM_SERVER_TOKENIZER_VOCAB"):
                proxy.find_vocab()

    def test_multiple_or_missing_candidates_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            install = root / "strata" / "install"
            install.mkdir(parents=True)
            with mock.patch.dict(os.environ, {"XDG_DATA_HOME": tmp}, clear=True), \
                    mock.patch.object(proxy, "UPSTREAM", ("127.0.0.1", 8070)), \
                    mock.patch("urllib.request.urlopen", return_value=Response({"data": [{"id": "alias"}]})):
                with self.assertRaisesRegex(RuntimeError, "No unique"):
                    proxy.find_vocab()
                for name in ("a", "b"):
                    tokenizer = root / name
                    tokenizer.mkdir()
                    (tokenizer / "vocab.json").write_text("{}")
                    (install / f"strata-{name}.json").write_text(json.dumps({
                        "model_name": "alias", "tokenizer": str(tokenizer),
                    }))
                with self.assertRaisesRegex(RuntimeError, "No unique"):
                    proxy.find_vocab()

    def test_model_alias_is_not_a_second_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            install = root / "strata" / "install"
            install.mkdir(parents=True)
            tokenizer = root / "tokenizer"
            tokenizer.mkdir()
            (tokenizer / "vocab.json").write_text("{}")
            (install / "strata-test.json").write_text(json.dumps({
                "model_name": "real-model", "aliases": ["alias"], "tokenizer": str(tokenizer),
            }))
            models = {"data": [{"id": "real-model"}, {"id": "alias", "alias_of": "real-model"}]}
            with mock.patch.dict(os.environ, {"XDG_DATA_HOME": tmp}, clear=True), \
                    mock.patch.object(proxy, "UPSTREAM", ("127.0.0.1", 8070)), \
                    mock.patch("urllib.request.urlopen", return_value=Response(models)):
                self.assertEqual(proxy.find_vocab(), (tokenizer / "vocab.json").resolve())


class ProxyErrorTests(unittest.TestCase):
    def test_unreachable_upstream_returns_json_502(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            unused_port = sock.getsockname()[1]
        server = ThreadingHTTPServer(("127.0.0.1", 0), proxy.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with mock.patch.object(proxy, "UPSTREAM", ("127.0.0.1", unused_port)):
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/health", timeout=5)
                self.assertEqual(error.exception.code, 502)
                data = json.load(error.exception)
                error.exception.close()
                self.assertEqual(data["error"]["type"], "upstream_connection_error")
                self.assertEqual(data["error"]["upstream"], f"127.0.0.1:{unused_port}")
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
