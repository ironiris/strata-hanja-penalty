#!/usr/bin/env python3
"""Optional Korean-output proxy for Strata; upstream remains unchanged."""
import http.client
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VOCAB = Path(os.environ["STRATA_TOKENIZER_VOCAB"]).expanduser()
UPSTREAM = (os.environ.get("STRATA_HOST", "127.0.0.1"), int(os.environ.get("STRATA_PORT", "8070")))
LISTEN = (os.environ.get("PROXY_HOST", "127.0.0.1"), int(os.environ.get("PROXY_PORT", "8071")))
PENALTY = float(os.environ.get("HANJA_PENALTY", "-4.0"))


def is_hanja(char):
    cp = ord(char)
    return (0x3400 <= cp <= 0x4DBF or 0x4E00 <= cp <= 0x9FFF
            or 0xF900 <= cp <= 0xFAFF or 0x20000 <= cp <= 0x323AF
            or 0x3040 <= cp <= 0x30FF or 0x31F0 <= cp <= 0x31FF
            or 0xFF66 <= cp <= 0xFF9F or 0x1B000 <= cp <= 0x1B16F)


def make_bias():
    vocab = json.loads(VOCAB.read_text())
    byte_values = list(range(33, 127)) + list(range(161, 173)) + list(range(174, 256))
    codepoints = byte_values[:]
    for value in range(256):
        if value not in byte_values:
            byte_values.append(value)
            codepoints.append(256 + len(codepoints) - 188)
    decoder = {chr(cp): byte for byte, cp in zip(byte_values, codepoints)}
    bias = {}
    for token, token_id in vocab.items():
        try:
            text = bytes(decoder[c] for c in token).decode("utf-8")
        except (KeyError, UnicodeDecodeError):
            continue
        if any(is_hanja(c) for c in text):
            bias[str(token_id)] = PENALTY
    return bias


BIAS = make_bias()


def korean_request(body):
    messages = body.get("messages", [])
    if not isinstance(messages, list):
        return False
    latest = next((m for m in reversed(messages) if isinstance(m, dict) and m.get("role") == "user"), {})
    content = latest.get("content", "")
    if isinstance(content, list):
        content = " ".join(p.get("text", "") for p in content if isinstance(p, dict) and isinstance(p.get("text"), str))
    if not isinstance(content, str):
        return False
    # Do not penalize translation requests: the heuristic cannot reliably infer their target language.
    if any(word in content.lower() for word in ("번역", "translate", "translation", "일본어", "중국어", "원문", "한자", "일어", "중문")):
        return False
    return any("\uac00" <= c <= "\ud7a3" for c in content)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def proxy(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 32 * 1024 * 1024:
                self.send_error(413)
                return
            body = self.rfile.read(length) if length else b""
            if self.command == "POST" and self.path.split("?")[0] in ("/v1/chat/completions", "/v1/messages"):
                data = json.loads(body)
                if isinstance(data, dict) and korean_request(data):
                    existing = data.get("logit_bias", {})
                    if isinstance(existing, dict):
                        data["logit_bias"] = {**BIAS, **existing}
                        body = json.dumps(data, ensure_ascii=False).encode()
            headers = {k: v for k, v in self.headers.items()
                       if k.lower() not in ("host", "content-length", "connection", "transfer-encoding")}
            headers["Content-Length"] = str(len(body))
            headers["Connection"] = "close"
            conn = http.client.HTTPConnection(*UPSTREAM, timeout=600)
            conn.request(self.command, self.path, body=body, headers=headers)
            response = conn.getresponse()
            self.send_response(response.status, response.reason)
            for key, value in response.getheaders():
                if key.lower() not in ("transfer-encoding", "connection", "content-length"):
                    self.send_header(key, value)
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            while chunk := response.read1(65536):
                self.wfile.write(chunk)
                self.wfile.flush()
            conn.close()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except (ValueError, json.JSONDecodeError):
            self.send_error(400, "Invalid request")
        except OSError:
            self.send_error(502, "Strata upstream unavailable")

    do_GET = proxy
    do_POST = proxy


if __name__ == "__main__":
    print(f"Strata Hanja proxy: {len(BIAS)} token penalties; {LISTEN[0]}:{LISTEN[1]}", flush=True)
    ThreadingHTTPServer(LISTEN, Handler).serve_forever()
