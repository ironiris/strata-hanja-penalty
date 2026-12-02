# Strata Hanja Penalty

[English](README.en.md) | 한국어

Strata의 Qwen3.8 Flash Next에서 한국어 답변에 섞이는 한자와 일본어 가나를 줄이기 위한 실험적인 로컬 프록시입니다. 모델이나 Strata 엔진은 수정하지 않습니다.

Qwen의 byte-level BPE 어휘에서 한자 또는 일본어 가나가 포함된 토큰을 찾고 채팅 요청의 `logit_bias`에 기본값 **-5.0**을 추가합니다. 이 문자들을 완전히 금지하지 않으며, 스트리밍 응답을 그대로 전달합니다.

## 요구사항

- Python 3.8 이상, 외부 Python 패키지 불필요
- `logit_bias`를 지원하는 Strata 엔진과 OpenAI 호환 채팅 API
- 실행 중인 모델과 **정확히 일치하는** Qwen 계열 byte-level BPE `vocab.json`

`vocab.json`은 모델의 토크나이저 파일입니다. 보통 모델을 준비할 때 함께 제공되므로 별도로 다운로드할 필요가 없습니다. Strata에서는 사용 중인 서버 설정 JSON의 `tokenizer` 항목에서 토크나이저 디렉터리를 확인한 뒤, 그 안의 `vocab.json` 경로를 지정하세요. 모델 파일 구성에 따라 해당 파일이 없을 수 있으므로 먼저 확인해 주세요.

다른 토크나이저에는 그대로 사용하지 마세요. 모델이나 토크나이저가 바뀌면 프록시를 해당 어휘로 다시 시작해야 합니다.

## 실행

```bash
export STRATA_TOKENIZER_VOCAB="$HOME/path/to/pack/tokenizer/vocab.json"
python3 proxy.py
```

기본적으로 `127.0.0.1:8071`에서 요청을 받아 `127.0.0.1:8070`의 Strata로 전달합니다. Strata가 다른 주소나 포트를 사용한다면 아래 환경변수로 변경하세요. OpenAI 호환 클라이언트의 Base URL은 설정한 프록시 주소에 `/v1`을 붙여 사용합니다. 프록시를 거치지 않고 기존 Strata 주소로 보낸 요청에는 패널티가 적용되지 않습니다.

| 환경변수 | 기본값 | 설명 |
|---|---|---|
| `STRATA_TOKENIZER_VOCAB` | 필수 | 모델의 `vocab.json` 경로 |
| `STRATA_HOST` | `127.0.0.1` | Strata 서버 주소 |
| `STRATA_PORT` | `8070` | Strata 서버 포트 |
| `PROXY_HOST` | `127.0.0.1` | 프록시 수신 주소 |
| `PROXY_PORT` | `8071` | 프록시 수신 포트 |
| `HANJA_PENALTY` | `-5.0` | 한자와 일본어 가나 토큰 로짓 편향, -100~100 |

예시:

```bash
curl http://127.0.0.1:8071/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"Qwen3.8FN","messages":[{"role":"user","content":"양자역학을 한국어로 설명해 주세요."}],"max_tokens":512,"stream":true}'
```

## 적용 범위

- `/v1/chat/completions`와 Anthropic 호환 `/v1/messages`의 마지막 사용자 메시지에 한글이 있을 때 적용합니다.
- 번역, 일본어, 중국어, 원문, 한자 관련 키워드가 있으면 보수적으로 적용하지 않습니다. 단순 키워드 판별이므로 의도를 정확히 구분하지 못할 수 있습니다.
- 요청에 `logit_bias` 객체가 있으면 해당 토큰의 명시적인 값이 프록시 기본값보다 우선합니다. 리스트 형식의 `logit_bias`는 변경하지 않습니다.
- 다른 엔드포인트는 그대로 전달합니다. `/v1/messages`의 `logit_bias`는 Anthropic 표준 필드가 아니라 Strata 확장 기능이므로, 해당 기능을 지원하는 Strata 서버가 필요합니다.

### Anthropic 호환 엔드포인트

Anthropic 호환 클라이언트도 프록시 주소를 사용하면 `/v1/messages` 요청에 같은 패널티가 적용됩니다.

```bash
curl http://127.0.0.1:8071/v1/messages \
  -H 'Content-Type: application/json' \
  -H 'anthropic-version: 2023-06-01' \
  -d '{"model":"Qwen3.8FN","max_tokens":512,"messages":[{"role":"user","content":"양자역학을 한국어로 설명해 주세요."}]}'
```

Anthropic 표준에는 `logit_bias` 필드가 없지만, 이 프록시는 Strata 전용으로 해당 필드를 요청에 추가합니다. Strata control 0.1.70 / 엔진 0.1.69 환경에서 엔진 반영과 일반·스트리밍 응답을 확인했습니다. 다른 Strata 버전에서는 지원 여부를 확인해 주세요.

## API 키

클라이언트가 보낸 `Authorization: Bearer ...` 헤더는 Strata로 전달됩니다.
키 검증은 Strata가 담당하며, 프록시에는 별도 인증 기능이 없습니다.
코드에서 헤더 전달은 확인했지만, API 키가 설정된 Strata에서 실제 인증 테스트는 아직 하지 않았습니다.

## 한계와 보안

- 일부 문자가 여러 바이트 토큰으로 나뉘면 단일 토큰 디코딩으로는 잡지 못할 수 있습니다.
- 패널티는 응답 본문만이 아니라 추론과 도구 호출 생성에도 영향을 줄 수 있습니다. 한자·원문 보존이 중요한 요청은 프록시를 거치지 않고 기존 Strata의 포트를 사용하세요.
- 요청마다 수만 개 토큰 ID가 전달됩니다. 응답 시작 시간과 디코딩 속도, MTP 수락률의 영향은 환경에 따라 측정해야 합니다.
- 이 프록시는 별도 인증이나 TLS를 제공하지 않습니다. 기본값인 로컬 바인딩을 유지하고, 외부에 노출하려면 별도의 인증 및 TLS 보호가 필요합니다.
- 현재 구현은 일반적인 Content-Length 기반 요청을 대상으로 하며, 범용 HTTP 프록시가 아닙니다.

## 참고 측정

가나 패널티를 추가하기 전, 한자 패널티만 사용해 V100 32GB 두 장, Strata 엔진 0.1.69, Qwen3.8 Flash Next IQ4_XS 및 MTP에서 양자역학 질문으로 각 2,048토큰을 한 번 생성했습니다.

| 설정 | 디코딩 속도 | 최종 답변 한자 |
|---|---:|---:|
| 패널티 없음 | 98.1 tokens/s | 4자 |
| -4 패널티 | 101.4 tokens/s | 0자 |

단일 측정이며 두 번째 요청에 프롬프트 캐시가 적용됐습니다. 성능 향상이나 완전한 한자 억제를 보장하는 수치가 아닙니다.

이후 한자와 가나에 `-5`를 적용하고 같은 질문을 각 설정에서 5회씩 실행해 첫 회를 제외한 4회를 비교했습니다. 패널티 없는 쪽은 평균 102.6 tokens/s, 답변에 한자 2자였고, `-5` 쪽은 평균 102.3 tokens/s, 답변에 한자와 가나가 없었습니다. 제한된 단일 질문의 결과이므로 일반적인 성능이나 완전한 억제를 보장하지 않습니다.
