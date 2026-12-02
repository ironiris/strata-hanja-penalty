# Strata Hanja Penalty

English | [한국어](README.md)

An experimental local proxy that reduces unwanted Hanja (CJK ideographs) and Japanese kana in Korean answers from Qwen3.8 Flash Next on Strata. It does not modify the model or the Strata engine.

The proxy finds tokens containing CJK ideographs or Japanese kana in a Qwen byte-level BPE vocabulary and adds a default **-5.0** `logit_bias` to eligible chat requests. This discourages the tokens rather than banning them. Streaming responses are forwarded as they arrive.

## Requirements

- Python 3.8 or later; no external Python packages
- A Strata engine with `logit_bias` support and an OpenAI-compatible chat API
- The Qwen-style byte-level BPE `vocab.json` that **exactly matches** the running model

`vocab.json` is a model tokenizer file, normally provided with the model, so a separate download is usually unnecessary. In Strata, check the `tokenizer` field in your server configuration JSON to find the tokenizer directory, then point to its `vocab.json`. Model file layouts can vary, so check that the file exists first.

Do not use a token list from a different tokenizer. If the model or tokenizer changes, restart the proxy with the matching vocabulary.

## Run

```bash
export STRATA_TOKENIZER_VOCAB="$HOME/path/to/pack/tokenizer/vocab.json"
python3 proxy.py
```

By default, the proxy listens on `127.0.0.1:8071` and forwards requests to Strata at `127.0.0.1:8070`. If your Strata server uses a different address or port, configure it using the environment variables below. Set your OpenAI-compatible client's base URL to the configured proxy address with `/v1` appended. Requests sent directly to your existing Strata address do not receive the penalty.

| Environment variable | Default | Description |
|---|---|---|
| `STRATA_TOKENIZER_VOCAB` | Required | Path to the model's `vocab.json` |
| `STRATA_HOST` | `127.0.0.1` | Strata server address |
| `STRATA_PORT` | `8070` | Strata server port |
| `PROXY_HOST` | `127.0.0.1` | Proxy listen address |
| `PROXY_PORT` | `8071` | Proxy listen port |
| `HANJA_PENALTY` | `-5.0` | Logit bias for Hanja and Japanese kana tokens, from -100 to 100 |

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

The proxy forwards the client's `Authorization: Bearer ...` header to Strata.
Strata validates the key; the proxy does not provide separate authentication.
Header forwarding has been checked in the code, but authentication against a key-protected Strata server has not yet been tested.

## Limitations and security

- Some characters span multiple byte tokens and may not be detected by decoding tokens individually.
- The penalty can affect reasoning and tool-call generation as well as the visible answer. Use your existing Strata port directly when preserving Hanja or source text is important.
- Tens of thousands of token IDs are added to each eligible request. Measure the impact on time to first token, decoding throughput and MTP acceptance in your environment.
- The proxy does not provide its own authentication or TLS. Keep the default loopback binding, or protect any external deployment with separate authentication and TLS.
- This is not a general-purpose HTTP proxy; the current implementation expects ordinary Content-Length-based requests.

## Example measurement

Before the kana penalty was added, one quantum-mechanics request was run for 2,048 output tokens per setting on two V100 32GB GPUs with Strata engine 0.1.69, Qwen3.8 Flash Next IQ4_XS and MTP:

| Setting | Decode speed | Hanja characters in final answer |
|---|---:|---:|
| No penalty | 98.1 tokens/s | 4 |
| -4 penalty | 101.4 tokens/s | 0 |

These are single runs, and the second request reused the prompt cache. They do not establish a general performance improvement or guarantee zero Hanja output.

In a later test with `-5` applied to both Hanja and kana, the same prompt was run five times per setting, excluding the first run for each. The four no-penalty runs averaged 102.6 tokens/s and contained two Hanja characters in the final answers; the four `-5` runs averaged 102.3 tokens/s and contained no Hanja or kana. This limited single-prompt test does not guarantee general performance or complete suppression.
