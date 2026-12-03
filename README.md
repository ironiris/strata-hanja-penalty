# Strata Hanja Penalty

[English](README.en.md) | 한국어

한국어 답변에 섞이는 한자와 일본어 가나를 줄이기 위한 실험적인 로컬 프록시입니다. 모델이나 서빙 엔진은 수정하지 않습니다.

Qwen의 byte-level BPE 어휘에서 한자 또는 일본어 가나가 포함된 토큰을 찾고 채팅 요청의 `logit_bias`에 기본값 **-5.0**을 추가합니다. 이 문자들을 완전히 금지하지 않으며, 스트리밍 응답을 그대로 전달합니다.

## 요구사항

- Python 3.8 이상, 외부 Python 패키지 불필요
- OpenAI 호환 채팅 API에서 `logit_bias`를 지원하는 서빙 엔진
- 실행 중인 모델과 **정확히 일치하는** Qwen 계열 byte-level BPE `vocab.json`

`vocab.json`은 모델의 토크나이저 파일입니다. 보통 모델을 준비할 때 함께 제공되므로 별도로 다운로드할 필요가 없습니다. 환경변수를 지정하지 않으면 로컬 서버의 `/v1/models`에서 모델명을 확인하고, Strata 설치 설정의 `tokenizer` 항목에서 일치하는 파일을 찾습니다. 결과가 없거나 여러 개인 경우 임의로 선택하지 않고 종료하므로 직접 경로를 지정하세요. Hugging Face 캐시나 엔진 프로세스는 검색하지 않습니다. 자동 감지는 로컬 서버와 단일 모델만 지원합니다.

다른 토크나이저에는 그대로 사용하지 마세요. 모델이나 토크나이저가 바뀌면 프록시를 해당 어휘로 다시 시작해야 합니다.

## 서빙 엔진 호환성

원칙적으로 OpenAI 호환 `/v1/chat/completions`에서 토큰 ID별 `logit_bias`를 지원하는 엔진이면 사용할 수 있습니다. 실행 중인 모델과 일치하는 토크나이저, 충분한 요청 크기 및 토큰 수 제한이 필요하며 엔진 버전과 투기 디코딩 설정에 따라 지원 여부가 달라질 수 있습니다.

- **실제 요청 테스트:** Strata와 1Cat-vLLM. 테스트한 1Cat-vLLM은 투기 디코딩을 켜면 `logit_bias`를 거부하여 끈 상태에서 확인했습니다.
- **문서 확인:** [vLLM](https://github.com/vllm-project/vllm/pull/67061)과 [SGLang](https://docs.sglang.io/docs/basic_usage/openai_api_completions#logit-bias-support)은 관련 지원을 문서 또는 변경 이력에서 확인했습니다. 해당 엔진·버전의 조합을 이 프록시로 모두 실측한 것은 아닙니다.

토크나이저 자동 감지는 현재 로컬 Strata 설정만 지원합니다. 다른 엔진이나 원격 서버는 `LLM_SERVER_TOKENIZER_VOCAB`을 직접 지정하세요. `/v1/messages` 지원은 Strata 전용 확장에 의존하므로 다른 엔진에서는 별도 확인이 필요합니다.

## 실행

```bash
python3 proxy.py
```

자동 감지가 실패하거나 원격 서버를 쓰는 경우에는 직접 지정합니다.

```bash
export LLM_SERVER_TOKENIZER_VOCAB="$HOME/path/to/pack/tokenizer/vocab.json"
python3 proxy.py
```

기본적으로 `127.0.0.1:8071`에서 요청을 받아 `127.0.0.1:8070`의 Strata로 전달합니다. Strata가 다른 주소나 포트를 사용한다면 아래 환경변수로 변경하세요. OpenAI 호환 클라이언트의 Base URL은 설정한 프록시 주소에 `/v1`을 붙여 사용합니다. 프록시를 거치지 않고 기존 Strata 주소로 보낸 요청에는 패널티가 적용되지 않습니다.

| 환경변수 | 기본값 | 설명 |
|---|---|---|
| `LLM_SERVER_TOKENIZER_VOCAB` | 자동 감지 | 모델의 `vocab.json` 경로; 지정하면 자동 감지보다 우선 |
| `LLM_SERVER_API_KEY` | 없음 | 자동 감지 시 모델 목록 조회에 사용할 API 키 |
| `LLM_SERVER_HOST` | `127.0.0.1` | 업스트림 LLM 서버 주소 |
| `LLM_SERVER_PORT` | `8070` | 업스트림 LLM 서버 포트 |
| `PROXY_HOST` | `127.0.0.1` | 프록시 수신 주소 |
| `PROXY_PORT` | `8071` | 프록시 수신 포트 |
| `HANJA_PENALTY` | `-5.0` | 한자와 일본어 가나 토큰 로짓 편향, -100~100 |

기존 `STRATA_TOKENIZER_VOCAB`, `STRATA_API_KEY`, `STRATA_HOST`, `STRATA_PORT`도 호환됩니다. 두 이름이 모두 설정되면 `LLM_SERVER_*`가 우선합니다.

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

클라이언트가 보낸 `Authorization: Bearer ...` 헤더는 업스트림 LLM 서버로 전달됩니다.
`LLM_SERVER_API_KEY`는 시작 시 모델 목록 자동 감지에만 사용하며, 클라이언트 요청에 자동으로 넣지 않습니다. 클라이언트는 필요한 인증 헤더를 직접 보내야 합니다.
키 검증은 업스트림 서버가 담당하며, 프록시에는 별도 인증 기능이 없습니다.
코드에서 헤더 전달은 확인했지만, API 키가 설정된 Strata에서 실제 인증 테스트는 아직 하지 않았습니다.

## 한계와 보안

- 업스트림 연결 실패는 `502` / `upstream_connection_error`, 응답 시간 초과는 `504` / `upstream_timeout`, 프록시 내부 오류는 `500` / `proxy_error` JSON으로 반환합니다. 오류에는 설정된 호스트와 포트만 표시하며 API 키는 포함하지 않습니다. 응답 대기 제한은 600초입니다. 업스트림이 반환한 HTTP 오류는 그대로 전달합니다. 스트리밍이 시작된 뒤 오류가 발생하면 HTTP 상태를 바꿀 수 없으므로 연결이 종료됩니다.
- 일부 문자가 여러 바이트 토큰으로 나뉘면 단일 토큰 디코딩으로는 잡지 못할 수 있습니다.
- 패널티는 응답 본문만이 아니라 추론과 도구 호출 생성에도 영향을 줄 수 있습니다. 한자·원문 보존이 중요한 요청은 프록시를 거치지 않고 기존 Strata의 포트를 사용하세요.
- 요청마다 수만 개 토큰 ID가 전달됩니다. 응답 시작 시간과 디코딩 속도, MTP 수락률의 영향은 환경에 따라 측정해야 합니다.
- 이 프록시는 별도 인증이나 TLS를 제공하지 않습니다. 기본값인 로컬 바인딩을 유지하고, 외부에 노출하려면 별도의 인증 및 TLS 보호가 필요합니다.
- 현재 구현은 일반적인 Content-Length 기반 요청을 대상으로 하며, 범용 HTTP 프록시가 아닙니다.

## 참고 측정

V100 32GB 두 장, Strata 엔진 0.1.69, Qwen3.8 Flash Next IQ4_XS 및 MTP에서 같은 양자역학 질문으로 각 설정을 5회씩 실행하고 첫 회를 제외한 4회를 비교했습니다. 각 요청은 2,048토큰을 생성했습니다.

| 설정 | 디코딩 속도 | 최종 답변 한자 |
|---|---:|---:|
| 패널티 없음 | 평균 102.6 tokens/s | 2자 |
| -5 패널티 | 평균 102.3 tokens/s | 0자 |

양쪽 모두 가나는 발견되지 않았습니다. 제한된 단일 질문의 결과이므로 일반적인 성능이나 완전한 억제를 보장하지 않습니다.
