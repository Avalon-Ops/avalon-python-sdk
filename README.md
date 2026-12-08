# avalonops

SDK oficial da [AvalonOps](https://github.com/Avalon-Ops) para Python — governança de IA com a ergonomia que você já conhece: um wrapper fino sobre o [SDK da OpenAI](https://github.com/openai/openai-python), com metadata de primeira classe, request-id capturado e feedback por requisição.

Ergonomia inspirada nos SDKs open source da Portkey; código próprio, MIT.

## Uso

### Pré-requisitos

1. Tenha o gateway AvalonOps da sua organização no ar e crie uma chave de API no console (menu **Chaves**).
2. Instale o SDK e exporte a chave — o SDK já sabe onde o gateway mora (`api.avalonops.com.br`):

```bash
pip install avalonops

export AVALON_API_KEY="SUA_CHAVE"
```

### Fazendo uma requisição

O gateway adere à assinatura do SDK da OpenAI — troque `from openai import OpenAI` por `from avalonops import Avalon` e o resto do seu código continua igual. O `model` usa o id `@slug/modelo` que o catálogo do console mostra.

```python
from avalonops import Avalon

client = Avalon(metadata={"_user": "seu-usuario"})

resposta = client.chat.completions.create(
    model="@teste/gpt-4",
    messages=[{"role": "user", "content": "Explique governança de IA em uma frase."}],
)
```

### Metadata de primeira classe

A convenção `_user` identifica quem chamou: alimenta o filtro de logs, os limites por usuário e o expurgo LGPD do gateway. O metadata do construtor vale para todas as chamadas; o por-request vence o do construtor, chave a chave. (`user` no corpo, padrão OpenAI, continua valendo — mas o metadata explícito vence o `user` do corpo; os defaults da chave e do workspace vencem o cliente.) Crie a chave já com `_user` no console e toda ferramenta fica identificada, mesmo sem passar metadata explícito por chamada.

```python
client.chat.completions.create(
    model="@teste/gpt-4",
    messages=[{"role": "user", "content": "oi"}],
    metadata={"_user": "outro-usuario"},
)
```

### Feedback por requisição

Toda resposta carrega o `x-avalon-request-id`, exposto como `request_id` — avalie a requisição com ele: `valor` é um inteiro de -10 a 10 (👍/👎 = 1/-1; as estrelas do console gravam 1 a 5); `peso` vai de 0 a 1, padrão 1; `metadata` é opcional (objeto de strings, até 128 caracteres por valor):

```python
client.feedback.create(request_id=resposta.request_id, valor=1)

# 4 estrelas, com metadata
client.feedback.create(request_id=resposta.request_id, valor=4, metadata={"_user": "ana"})
```

### Trace e spans (RN-TR-10)

Sem trace, cada requisição já é um trace de 1 span — o id vem no header `x-avalon-trace-id` da resposta. Para agrupar chamadas relacionadas (uma cadeia de fallback, os passos de um agente) informe `trace_id` — e, se quiser, `span_id`, `span_name`, `parent_span_id` — no construtor, valendo para toda chamada do cliente, ou por chamada, que vence o construtor campo a campo. Ausente não manda o header; a validação (formato, tamanho) é do gateway. Os valores de `trace_id`, `span_id`, `span_name` e `parent_span_id` precisam ser ASCII imprimível (sem acento nem caractere de controle), de 1 a 128 caracteres — fora disso o gateway responde 400 `trace_invalido`.

```python
cliente_com_trace = Avalon(trace_id="trace-do-agente", span_name="agente")

cliente_com_trace.chat.completions.create(
    model="@teste/gpt-4",
    messages=[{"role": "user", "content": "passo 1"}],
    span_name="passo-1",
)
```

`feedback.create` também aceita `trace_id` no lugar de `request_id` — exatamente um dos dois — para avaliar o trace inteiro pela raiz:

```python
client.feedback.create(trace_id="trace-do-agente", valor=1)
```

### O catálogo da sua organização

No formato OpenAI, com os ids `@slug/modelo` prontos para copiar:

```python
modelos = client.models.list()
```

## Configuração

| Variável | Papel |
|---|---|
| `AVALON_API_KEY` | Chave da API (a mesma do console) — obrigatória |
| `AVALON_BASE_URL` | Opcional: outra instalação (dev/staging), como RAIZ sem `/v1` — o SDK completa. Sem ela, vale `https://api.avalonops.com.br` |
| `debug` | Só no construtor (não é env): `False` omite request/response do log do gateway — as métricas e o `_user` continuam registrados |
| `trace_id`, `span_id`, `span_name`, `parent_span_id` | Só no construtor/por chamada (não são env): agrupam chamadas no mesmo trace — veja [Trace e spans](#trace-e-spans-rn-tr-10) |

Ambas (`AVALON_API_KEY`/`AVALON_BASE_URL`) também podem vir no construtor (`api_key`, `base_url`), que vence a env; a base resolvida fica em `client.base_url`.

Streaming, tipos e retries são os do SDK `openai` — inclusive `stream=True`, cujo objeto de stream também expõe `request_id`.

## Licença

MIT — [LICENSE](https://github.com/Avalon-Ops/avalon-python-sdk/blob/main/LICENSE). Documentação completa na sua instalação do console, em `/docs/conectar`.
