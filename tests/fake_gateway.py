"""Fake HTTP real do gateway (RN-SDK-06): porta efêmera, grava a última
requisição, responde formas fixas. NUNCA mock do transporte. Erro na forma
real do núcleo: {"erro": {"codigo", "mensagem"}}; toda resposta carrega
x-avalon-request-id."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

REQUEST_ID_DO_FAKE = "11111111-2222-4333-8444-555555555555"
UUID_INEXISTENTE = "00000000-0000-4000-8000-000000000404"
REQUEST_ID_ERRO_500 = "00000000-0000-4000-8000-000000000500"

# Mensagem genérica para politicaDeForma (RN-FE-01/02/05): valor_invalido,
# peso_invalido, metadata_invalida devem devolver isso ao cliente; o motivo
# fica apenas no log do servidor.
MENSAGEM_GENERICA_POLICIA_DE_FORMA = "A requisição não está no formato aceito pela sua organização."

CHAT_COMPLETION = {
    "id": "chatcmpl-fake", "object": "chat.completion", "created": 1727180000, "model": "gpt-4",
    "choices": [{"index": 0, "message": {"role": "assistant", "content": "olá"}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
}

EMBEDDINGS = {
    "object": "list",
    "data": [{"object": "embedding", "index": 0, "embedding": [0.1, 0.2]}],
    "model": "text-embedding-3-small", "usage": {"prompt_tokens": 1, "total_tokens": 1},
}

MODELS = {
    "object": "list",
    "data": [{"id": "@teste/gpt-4", "object": "model", "created": 1727180000, "owned_by": "teste",
              "rotulo": None, "modelo": "gpt-4", "providerSlug": "openai"}],
}


def _chunk(conteudo: str) -> dict[str, Any]:
    return {
        "id": "chatcmpl-fake", "object": "chat.completion.chunk", "created": 1727180000,
        "model": "gpt-4",
        "choices": [{"index": 0, "delta": {"content": conteudo}, "finish_reason": None}],
    }


def _erro(codigo: str, mensagem: str) -> dict[str, Any]:
    return {"erro": {"codigo": codigo, "mensagem": mensagem}}


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:  # silencia o stderr do CI
        pass

    def _gravar(self, corpo: dict[str, Any] | None) -> None:
        self.server.ultima = {  # type: ignore[attr-defined]
            "metodo": self.command,
            "rota": self.path,
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "corpo": corpo,
        }

    def _responder(self, status: int, corpo: dict[str, Any]) -> None:
        dados = json.dumps(corpo).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("x-avalon-request-id", REQUEST_ID_DO_FAKE)
        self.send_header("content-length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def _responder_stream(self) -> None:
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("x-avalon-request-id", REQUEST_ID_DO_FAKE)
        self.end_headers()
        for pedaco in ("o", "lá"):
            self.wfile.write(f"data: {json.dumps(_chunk(pedaco))}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def do_GET(self) -> None:
        self._gravar(None)
        if self.path == "/v1/models":
            return self._responder(200, MODELS)
        return self._responder(404, _erro("rota_inexistente", "Recurso não encontrado."))

    def do_POST(self) -> None:
        tamanho = int(self.headers.get("content-length") or 0)
        corpo: dict[str, Any] = json.loads(self.rfile.read(tamanho) or b"{}")
        self._gravar(corpo)

        # RN-TR-04/07: o núcleo grava o trace de toda chamada de chat/
        # embeddings (sem header, o trace é a própria requisição) e o
        # feedback por trace só acha o que foi gravado — o fake lembra os
        # traces vistos, como o núcleo.
        if self.path in ("/v1/chat/completions", "/v1/embeddings"):
            self.server.traces_conhecidos.add(  # type: ignore[attr-defined]
                self.headers.get("x-avalon-trace-id") or REQUEST_ID_DO_FAKE
            )

        if self.path == "/v1/chat/completions":
            if str(corpo.get("model", "")).startswith("@nega/"):
                return self._responder(403, _erro("modelo_nao_permitido", "Você não tem permissão para esta ação."))
            if corpo.get("stream") is True:
                return self._responder_stream()
            return self._responder(200, CHAT_COMPLETION)
        if self.path == "/v1/embeddings":
            return self._responder(200, EMBEDDINGS)
        if self.path == "/v1/feedback":
            request_id = str(corpo.get("request_id", ""))
            valor = corpo.get("valor")
            # Espelho de routes/feedback.ts (RN-TR-07): EXATAMENTE um de
            # request_id/trace_id — os dois ou nenhum → 400
            # alvo_feedback_invalido com a frase genérica; trace_id fora da
            # forma dos headers → 400 trace_id_invalido. A forma (N3 da
            # revisão final do Bloco C, S2): 1 a 128 caracteres, só ASCII
            # IMPRIMÍVEL (0x20–0x7E) — acento e controles C0/C1 ficam de fora.
            tem_requisicao = corpo.get("request_id") is not None
            tem_trace = corpo.get("trace_id") is not None
            if tem_requisicao == tem_trace:
                return self._responder(
                    400, _erro("alvo_feedback_invalido", MENSAGEM_GENERICA_POLICIA_DE_FORMA)
                )
            trace_id = corpo.get("trace_id")
            if tem_trace and (
                not isinstance(trace_id, str)
                or not trace_id
                or len(trace_id) > 128
                or any(not 0x20 <= ord(c) <= 0x7E for c in trace_id)
            ):
                return self._responder(
                    400, _erro("trace_id_invalido", MENSAGEM_GENERICA_POLICIA_DE_FORMA)
                )
            # S1 (revisão final do Bloco C): a ORDEM do núcleo é forma do alvo
            # → valor → peso → metadata → busca. As buscas (404 de
            # trace/request desconhecido, e o 500 simulado) ficam DEPOIS da
            # validação inteira, lá embaixo — antes o 404 saía primeiro, e o
            # fake era mais falante que o núcleo.
            # Literais copiados de governanca-plataforma/src/feedback/validacao.ts
            # (RN-FE-09) — fidelidade byte a byte com o gateway real, não só a
            # faixa: `valor` é INTEIRO (bool é subclasse de int em Python, por
            # isso a exclusão explícita), `peso` tem teto em 1 (não só piso em 0).
            #
            # Fix M1 da revisão final: JSON manda 4.0 → o núcleo (JS) recebe o
            # número 4 e `Number.isInteger(4)` passa — JS não distingue
            # int/float. `isinstance(valor, int)` sozinho recusava 4.0 (é
            # `float` em Python), mais estrito que o gateway real.
            # `valor.is_integer()` cobre o float integral sem abrir mão de
            # recusar fracionário (4.5).
            valor_e_inteiro = (isinstance(valor, int) and not isinstance(valor, bool)) or (
                isinstance(valor, float) and valor.is_integer()
            )
            if not valor_e_inteiro or valor < -10 or valor > 10:
                # Fix I6 da revisão final: mensagem ESPECÍFICA (a regra em
                # si), espelhando o 3º argumento de politicaDeForma que o
                # núcleo agora passa — não mais a genérica.
                return self._responder(
                    400, _erro("valor_invalido", "valor deve ser um inteiro entre -10 e 10.")
                )
            peso_bruto = corpo.get("peso")
            peso = 1 if peso_bruto is None else peso_bruto
            if not isinstance(peso, (int, float)) or isinstance(peso, bool) or peso < 0 or peso > 1:
                return self._responder(
                    400, _erro("peso_invalido", "peso deve ser um número entre 0 e 1.")
                )
            # Fix M2 da revisão final: o núcleo valida `metadata` via
            # `validarMetadataDefault` nas duas rotas (objeto de strings, até
            # 128 caracteres por valor, 400 metadata_invalida genérico) — o
            # fake não validava nada, e a resposta 201 não ecoava o campo (o
            # núcleo ecoa).
            #
            # N3(b) da re-revisão final do Bloco A: o núcleo real SEMPRE
            # devolve `metadata` na resposta 201 — objeto vazio quando o
            # campo não veio no corpo, nunca a chave ausente. O fake só
            # ecoava quando `metadata_bruta` não era None; corrigido para
            # sempre montar o dict (vazio por padrão).
            metadata_bruta = corpo.get("metadata")
            metadata: dict[str, str] = {}
            if metadata_bruta is not None:
                if not isinstance(metadata_bruta, dict):
                    return self._responder(
                        400, _erro("metadata_invalida", MENSAGEM_GENERICA_POLICIA_DE_FORMA)
                    )
                for k, v in metadata_bruta.items():
                    if not isinstance(v, str) or len(v) > 128:
                        return self._responder(
                            400, _erro("metadata_invalida", MENSAGEM_GENERICA_POLICIA_DE_FORMA)
                        )
                    metadata[k] = v
            # A busca, por último (S1): trace inexistente → o MESMO 404 único
            # de request_id inexistente; conhecido → a avaliação cai na
            # requisição raiz.
            log_id_do_alvo = request_id
            if tem_trace:
                if trace_id not in self.server.traces_conhecidos:  # type: ignore[attr-defined]
                    return self._responder(404, _erro("nao_encontrado", "Recurso não encontrado."))
                log_id_do_alvo = REQUEST_ID_DO_FAKE
            if request_id == REQUEST_ID_ERRO_500:
                # RN-SDK-05/F5: conta só as chegadas do sentinela de retry —
                # não polui com os outros testes de feedback do mesmo fake.
                self.server.contagem_feedback_erro_500 += 1  # type: ignore[attr-defined]
                return self._responder(500, _erro("erro_interno", "Falha interna simulada."))
            if request_id == UUID_INEXISTENTE:
                return self._responder(404, _erro("nao_encontrado", "Recurso não encontrado."))
            resposta_ok: dict[str, Any] = {
                "id": "fb-1",
                "logId": log_id_do_alvo,
                "valor": valor,
                "peso": peso,
                "metadata": metadata,
            }
            return self._responder(201, resposta_ok)
        return self._responder(404, _erro("rota_inexistente", "Recurso não encontrado."))


class FakeGateway:
    def __init__(self) -> None:
        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._servidor.ultima = None  # type: ignore[attr-defined]
        self._servidor.contagem_feedback_erro_500 = 0  # type: ignore[attr-defined]
        self._servidor.traces_conhecidos = set()  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self._servidor.serve_forever, daemon=True)
        self._thread.start()
        self.url = f"http://127.0.0.1:{self._servidor.server_address[1]}"

    def ultima(self) -> dict[str, Any]:
        gravada = self._servidor.ultima  # type: ignore[attr-defined]
        if gravada is None:
            raise AssertionError("nenhuma requisição chegou ao fake")
        return gravada

    def contagem_feedback(self) -> int:
        return self._servidor.contagem_feedback_erro_500  # type: ignore[attr-defined,no-any-return]

    def parar(self) -> None:
        self._servidor.shutdown()
        self._servidor.server_close()
