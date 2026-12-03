#!/usr/bin/env python3
"""Optional Korean-output proxy for an OpenAI-compatible LLM server."""
import http.client
import json
import os
import socket
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

def env_value(name, legacy, default=""):
    return os.environ.get(name, os.environ.get(legacy, default))


UPSTREAM = (env_value("LLM_SERVER_HOST", "STRATA_HOST", "127.0.0.1"),
            int(env_value("LLM_SERVER_PORT", "STRATA_PORT", "8070")))
LISTEN = (os.environ.get("PROXY_HOST", "127.0.0.1"), int(os.environ.get("PROXY_PORT", "8071")))
PENALTY = float(os.environ.get("HANJA_PENALTY", "-5.0"))


def is_hanja(char):
    cp = ord(char)
    return (0x3400 <= cp <= 0x4DBF or 0x4E00 <= cp <= 0x9FFF
            or 0xF900 <= cp <= 0xFAFF or 0x20000 <= cp <= 0x323AF
            or 0x3040 <= cp <= 0x30FF or 0x31F0 <= cp <= 0x31FF
            or 0xFF66 <= cp <= 0xFF9F or 0x1B000 <= cp <= 0x1B16F)


def find_vocab():
    explicit = env_value("LLM_SERVER_TOKENIZER_VOCAB", "STRATA_TOKENIZER_VOCAB")
    if explicit:
        return Path(explicit).expanduser()
    if UPSTREAM[0] not in ("127.0.0.1", "localhost", "::1"):
        raise RuntimeError("Remote server: set LLM_SERVER_TOKENIZER_VOCAB explicitly")
    url = f"http://{UPSTREAM[0]}:{UPSTREAM[1]}/v1/models"
    if UPSTREAM[0] == "::1":
        url = f"http://[::1]:{UPSTREAM[1]}/v1/models"
    request = urllib.request.Request(url)
    api_key = env_value("LLM_SERVER_API_KEY", "STRATA_API_KEY")
    if api_key:
        request.add_header("Authorization", "Bearer " + api_key)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            models = json.load(response).get("data", [])
    except (OSError, ValueError) as exc:
        raise RuntimeError("Cannot query /v1/models; set LLM_SERVER_TOKENIZER_VOCAB explicitly") from exc
    ids = {
        item.get("alias_of") or item["id"]
        for item in models
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    if len(ids) != 1:
        raise RuntimeError("Expected exactly one served model; set LLM_SERVER_TOKENIZER_VOCAB explicitly")
    model = next(iter(ids))
    config_dir = Path(os.environ.get("XDG_DATA_HOME", "~/.local/share")).expanduser() / "strata" / "install"
    candidates = set()
    for path in config_dir.glob("strata-*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            aliases = data.get("aliases", [])
            names = {data.get("model_name")}
            if isinstance(aliases, list):
                names.update(a for a in aliases if isinstance(a, str))
            if model not in names or not isinstance(data.get("tokenizer"), str):
                continue
            tokenizer = Path(data["tokenizer"]).expanduser()
            if not tokenizer.is_absolute():
                tokenizer = path.parent / tokenizer
            vocab = (tokenizer / "vocab.json").resolve()
            if vocab.is_file():
                candidates.add(vocab)
        except (OSError, ValueError, TypeError):
            continue
    if len(candidates) != 1:
        raise RuntimeError("No unique matching Strata tokenizer; set LLM_SERVER_TOKENIZER_VOCAB explicitly")
    return candidates.pop()


def make_bias(vocab_path):
    vocab = json.loads(vocab_path.read_text(encoding="utf-8"))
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


BIAS = {}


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

    def json_error(self, status, kind, message):
        payload = json.dumps({
            "error": {
                "type": kind,
                "message": message,
                "upstream": f"{UPSTREAM[0]}:{UPSTREAM[1]}",
            }
        }, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)
        self.close_connection = True

    def proxy(self):
        response_started = False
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
            response_started = True
            self.close_connection = True
            while chunk := response.read1(65536):
                self.wfile.write(chunk)
                self.wfile.flush()
            conn.close()
        except BrokenPipeError:
            self.close_connection = True
        except (ValueError, json.JSONDecodeError):
            if response_started:
                self.close_connection = True
            else:
                self.json_error(400, "invalid_request", "요청 형식이 올바르지 않습니다.")
        except (socket.timeout, TimeoutError):
            if response_started:
                self.close_connection = True
            else:
                self.json_error(504, "upstream_timeout", "설정된 업스트림 LLM 서버의 응답 시간이 초과됐습니다.")
        except (OSError, http.client.HTTPException):
            if response_started:
                self.close_connection = True
            else:
                self.json_error(502, "upstream_connection_error", "설정된 업스트림 LLM 서버에 연결할 수 없습니다.")
        except Exception:
            if response_started:
                self.close_connection = True
            else:
                self.json_error(500, "proxy_error", "프록시 내부에서 오류가 발생했습니다.")

    do_GET = proxy
    do_POST = proxy


if __name__ == "__main__":
    BIAS = make_bias(find_vocab())
    print(f"Strata Hanja proxy: {len(BIAS)} token penalties; {LISTEN[0]}:{LISTEN[1]}", flush=True)
    ThreadingHTTPServer(LISTEN, Handler).serve_forever()
