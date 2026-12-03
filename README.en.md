# Strata Hanja Penalty

English | [한국어](README.md)

An experimental local proxy that reduces unwanted Hanja (CJK ideographs) and Japanese kana in Korean answers. It does not modify the model or serving engine.

The proxy finds tokens containing CJK ideographs or Japanese kana in a Qwen byte-level BPE vocabulary and adds a default **-5.0** `logit_bias` to eligible chat requests. This discourages the tokens rather than banning them. Streaming responses are forwarded as they arrive.

## Requirements

- Python 3.8 or later; no external Python packages
- A serving engine with `logit_bias` support on its OpenAI-compatible chat API
- The Qwen-style byte-level BPE `vocab.json` that **exactly matches** the running model

`vocab.json` is a model tokenizer file normally provided with the model. Without an explicit path, the proxy queries the local server's `/v1/models` and looks for the matching `tokenizer` path in installed Strata settings. If none or multiple candidates are found, it stops instead of guessing; set the path explicitly in that case. Hugging Face caches and engine processes are not searched. Automatic detection is limited to local servers with one model.

Do not use a token list from a different tokenizer. If the model or tokenizer changes, restart the proxy with the matching vocabulary.

## Serving engine compatibility

In principle, engines supporting per-token `logit_bias` on OpenAI-compatible `/v1/chat/completions` can be used. The tokenizer must match the running model and the engine must accept the request size and number of tokens. Support can vary with the engine version and speculative decoding configuration.

- **Tested with real requests:** Strata and 1Cat-vLLM. The tested 1Cat-vLLM rejected `logit_bias` with speculative decoding enabled, so it was tested with speculation disabled.
- **Documentation checked:** support is described in [vLLM's change history](https://github.com/vllm-project/vllm/pull/67061) and the [SGLang documentation](https://docs.sglang.io/docs/basic_usage/openai_api_completions#logit-bias-support). Not every engine and version combination has been tested with this proxy.

Tokenizer auto-detection currently supports only local Strata configuration. Set `LLM_SERVER_TOKENIZER_VOCAB` explicitly for other engines or remote servers. `/v1/messages` relies on a Strata-specific extension and requires separate verification with other engines.

## Run

```bash
python3 proxy.py
```

If detection fails or the server is remote, specify the path explicitly:

```bash
export LLM_SERVER_TOKENIZER_VOCAB="$HOME/path/to/pack/tokenizer/vocab.json"
python3 proxy.py
```

By default, the proxy listens on `127.0.0.1:8071` and forwards requests to Strata at `127.0.0.1:8070`. If your Strata server uses a different address or port, configure it using the environment variables below. Set your OpenAI-compatible client's base URL to the configured proxy address with `/v1` appended. Requests sent directly to your existing Strata address do not receive the penalty.

| Environment variable | Default | Description |
|---|---|---|
| `LLM_SERVER_TOKENIZER_VOCAB` | Auto-detect | Model `vocab.json` path; overrides detection |
| `LLM_SERVER_API_KEY` | None | API key used to query the model list during detection |
| `LLM_SERVER_HOST` | `127.0.0.1` | Upstream LLM server address |
| `LLM_SERVER_PORT` | `8070` | Upstream LLM server port |
| `PROXY_HOST` | `127.0.0.1` | Proxy listen address |
| `PROXY_PORT` | `8071` | Proxy listen port |
| `HANJA_PENALTY` | `-5.0` | Logit bias for Hanja and Japanese kana tokens, from -100 to 100 |

The older `STRATA_TOKENIZER_VOCAB`, `STRATA_API_KEY`, `STRATA_HOST` and `STRATA_PORT` names remain supported. If both names are set, `LLM_SERVER_*` takes precedence.

Example:

```bash
curl http://127.0.0.1:8071/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"Qwen3.8FN","messages":[{"role":"user","content":"양자역학을 한국어로 설명해 주세요."}],"max_tokens":512,"stream":true}'
```

## When the penalty applies

- To `/v1/chat/completions` and the Anthropic-compatible `/v1/messages` when the latest user message contains Hangul.
- Requests containing keywords associated with translation, Japanese, Chinese, original text or Hanja are excluded conservatively. This keyword heuristic can misclassify requests.
- If a request provides a `logit_bias` object, its explicit token values take precedence over the proxy defaults. List-form `logit_bias` is passed through unchanged.
- Other endpoints are forwarded without a penalty. `logit_bias` on `/v1/messages` is a Strata extension, not a standard Anthropic field; it requires a Strata server that supports it.

### Anthropic-compatible endpoint

Anthropic-compatible clients can use the proxy address to apply the same penalty to `/v1/messages` requests.

```bash
curl http://127.0.0.1:8071/v1/messages \
  -H 'Content-Type: application/json' \
  -H 'anthropic-version: 2023-06-01' \
  -d '{"model":"Qwen3.8FN","max_tokens":512,"messages":[{"role":"user","content":"양자역학을 한국어로 설명해 주세요."}]}'
```

The proxy adds `logit_bias` as a Strata-specific extension; it is not a standard Anthropic field. The engine's handling of the field, plus non-streaming and streaming responses, were checked with Strata control 0.1.70 and engine 0.1.69. Verify support when using a different Strata version.

## API keys

The proxy forwards the client's `Authorization: Bearer ...` header to the upstream LLM server.
`LLM_SERVER_API_KEY` is used only to query the model list during startup and is not automatically added to client requests. Clients must send their own authentication headers.
The upstream server validates the key; the proxy does not provide separate authentication.
Header forwarding has been checked in the code, but authentication against a key-protected Strata server has not yet been tested.

## Limitations and security

- Connection failures return JSON with `502` / `upstream_connection_error`, timeouts return `504` / `upstream_timeout`, and internal failures return `500` / `proxy_error`. Errors include only the configured upstream host and port, never the API key. The response timeout is 600 seconds. Upstream HTTP errors are passed through unchanged. After streaming begins, the HTTP status cannot be changed; the connection is closed on failure.
- Some characters span multiple byte tokens and may not be detected by decoding tokens individually.
- The penalty can affect reasoning and tool-call generation as well as the visible answer. Use your existing Strata port directly when preserving Hanja or source text is important.
- Tens of thousands of token IDs are added to each eligible request. Measure the impact on time to first token, decoding throughput and MTP acceptance in your environment.
- The proxy does not provide its own authentication or TLS. Keep the default loopback binding, or protect any external deployment with separate authentication and TLS.
- This is not a general-purpose HTTP proxy; the current implementation expects ordinary Content-Length-based requests.

## Example measurement

On two V100 32GB GPUs with Strata engine 0.1.69, Qwen3.8 Flash Next IQ4_XS and MTP, the same quantum-mechanics prompt was run five times per setting, excluding the first run for each. Each request generated 2,048 tokens:

| Setting | Decode speed | Hanja characters in final answer |
|---|---:|---:|
| No penalty | 102.6 tokens/s average | 2 |
| -5 penalty | 102.3 tokens/s average | 0 |

No kana appeared in either group. This limited single-prompt test does not guarantee general performance or complete suppression.
