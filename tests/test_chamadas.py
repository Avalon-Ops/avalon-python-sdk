from __future__ import annotations

import json

import pytest
from openai import APIStatusError

from avalonops import Avalon

from .fake_gateway import REQUEST_ID_DO_FAKE, FakeGateway

MENSAGENS = [{"role": "user", "content": "oi"}]


def _novo(fake: FakeGateway, metadata: dict | None = None) -> Avalon:
    return Avalon(api_key="gov_teste", base_url=fake.url, metadata=metadata)


def test_metadata_do_construtor_vira_x_metadata(fake: FakeGateway) -> None:
    _novo(fake, {"_user": "fabio"}).chat.completions.create(model="@teste/gpt-4", messages=MENSAGENS)
    assert json.loads(fake.ultima()["headers"]["x-metadata"]) == {"_user": "fabio"}


def test_merge_por_chave_e_corpo_sem_metadata(fake: FakeGateway) -> None:
    _novo(fake, {"_user": "fabio", "time": "plataforma"}).chat.completions.create(
        model="@teste/gpt-4", messages=MENSAGENS, metadata={"_user": "lorena"}
    )
    ultima = fake.ultima()
    assert json.loads(ultima["headers"]["x-metadata"]) == {"_user": "lorena", "time": "plataforma"}
    assert "metadata" not in ultima["corpo"]
    assert ultima["corpo"]["model"] == "@teste/gpt-4"


def test_sem_metadata_o_header_nao_vai(fake: FakeGateway) -> None:
    _novo(fake).chat.completions.create(model="@teste/gpt-4", messages=MENSAGENS)
    assert "x-metadata" not in fake.ultima()["headers"]


def test_request_id_na_resposta_nao_stream(fake: FakeGateway) -> None:
    resposta = _novo(fake).chat.completions.create(model="@teste/gpt-4", messages=MENSAGENS)
    assert resposta.request_id == REQUEST_ID_DO_FAKE
    assert resposta.choices[0].message.content == "olá"


def test_request_id_fica_fora_do_model_dump(fake: FakeGateway) -> None:
    """F6: object.__setattr__ mantém o id fora de model_dump()/to_json() —
    paridade com o Node (Object.defineProperty não-enumerável)."""
    resposta = _novo(fake).chat.completions.create(model="@teste/gpt-4", messages=MENSAGENS)
    assert "request_id" not in resposta.model_dump()
    assert resposta.request_id == REQUEST_ID_DO_FAKE


def test_request_id_no_stream_e_chunks_fluem(fake: FakeGateway) -> None:
    stream = _novo(fake).chat.completions.create(model="@teste/gpt-4", messages=MENSAGENS, stream=True)
    texto = "".join(chunk.choices[0].delta.content or "" for chunk in stream)
    assert texto == "olá"
    assert stream.request_id == REQUEST_ID_DO_FAKE  # type: ignore[union-attr]


def test_embeddings_metadata_e_request_id(fake: FakeGateway) -> None:
    resposta = _novo(fake, {"_user": "fabio"}).embeddings.create(
        model="text-embedding-3-small", input="oi"
    )
    assert resposta.request_id == REQUEST_ID_DO_FAKE
    assert fake.ultima()["rota"] == "/v1/embeddings"
    assert json.loads(fake.ultima()["headers"]["x-metadata"]) == {"_user": "fabio"}


def test_metadata_com_acento_sobrevive_ascii_no_header(fake: FakeGateway) -> None:
    resposta = _novo(fake, {"_user": "João"}).chat.completions.create(
        model="@teste/gpt-4", messages=MENSAGENS
    )
    header = fake.ultima()["headers"]["x-metadata"]
    header.encode("ascii")  # não levanta UnicodeEncodeError
    assert json.loads(header)["_user"] == "João"
    assert resposta.choices[0].message.content == "olá"


def test_construtor_manda_os_4_headers_de_trace_em_toda_chamada_inclusive_models_list(
    fake: FakeGateway,
) -> None:
    cliente = Avalon(
        api_key="gov_teste", base_url=fake.url,
        trace_id="trace-1", span_id="span-1", span_name="raiz", parent_span_id="pai-1",
    )
    cliente.chat.completions.create(model="@teste/gpt-4", messages=MENSAGENS)
    headers = fake.ultima()["headers"]
    assert headers["x-avalon-trace-id"] == "trace-1"
    assert headers["x-avalon-span-id"] == "span-1"
    assert headers["x-avalon-span-name"] == "raiz"
    assert headers["x-avalon-parent-span-id"] == "pai-1"

    cliente.models.list()
    assert fake.ultima()["headers"]["x-avalon-trace-id"] == "trace-1"


def test_por_chamada_vence_o_construtor_campo_a_campo(fake: FakeGateway) -> None:
    cliente = Avalon(
        api_key="gov_teste", base_url=fake.url,
        trace_id="trace-construtor", span_name="raiz-construtor",
    )
    cliente.chat.completions.create(
        model="@teste/gpt-4", messages=MENSAGENS,
        trace_id="trace-chamada", span_id="span-chamada",
    )
    headers = fake.ultima()["headers"]
    assert headers["x-avalon-trace-id"] == "trace-chamada"
    assert headers["x-avalon-span-id"] == "span-chamada"
    assert headers["x-avalon-span-name"] == "raiz-construtor"


def test_sem_trace_nenhum_nenhum_header_de_trace_e_enviado(fake: FakeGateway) -> None:
    _novo(fake).chat.completions.create(model="@teste/gpt-4", messages=MENSAGENS)
    headers = fake.ultima()["headers"]
    assert "x-avalon-trace-id" not in headers
    assert "x-avalon-span-id" not in headers
    assert "x-avalon-span-name" not in headers
    assert "x-avalon-parent-span-id" not in headers


def test_trace_por_chamada_nao_vaza_para_o_corpo(fake: FakeGateway) -> None:
    _novo(fake).chat.completions.create(
        model="@teste/gpt-4", messages=MENSAGENS, trace_id="trace-x", span_name="etapa"
    )
    corpo = fake.ultima()["corpo"]
    assert "trace_id" not in corpo
    assert "span_name" not in corpo


def test_embeddings_trace_por_chamada_funciona_igual(fake: FakeGateway) -> None:
    _novo(fake).embeddings.create(model="text-embedding-3-small", input="oi", trace_id="trace-emb")
    assert fake.ultima()["headers"]["x-avalon-trace-id"] == "trace-emb"


def test_models_list_cru(fake: FakeGateway) -> None:
    ids = [m.id for m in _novo(fake).models.list()]
    assert ids == ["@teste/gpt-4"]


def test_403_chega_cru_como_erro_do_sdk_openai(fake: FakeGateway) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).chat.completions.create(model="@nega/gpt-4", messages=MENSAGENS)
    assert capturado.value.status_code == 403
    # O corpo {erro:{codigo}} não é a forma OpenAI — basta que UMA superfície
    # do erro (body/mensagem) carregue o código intacto.
    superficie = json.dumps({"body": capturado.value.body, "mensagem": str(capturado.value)})
    assert "modelo_nao_permitido" in superficie


def test_debug_false_toda_chamada_leva_x_avalon_debug_false_inclusive_models_list(
    fake: FakeGateway,
) -> None:
    """RN-NT-07/08: espelho da Task 8 do SDK node — debug=False injeta o
    header em default_headers do cliente openai, então TODA chamada leva,
    inclusive models.list() (que não passa pelo merge de metadata)."""
    cliente = Avalon(api_key="gov_teste", base_url=fake.url, debug=False)
    cliente.chat.completions.create(model="@teste/gpt-4", messages=MENSAGENS)
    assert fake.ultima()["headers"]["x-avalon-debug"] == "false"

    cliente.models.list()
    assert fake.ultima()["headers"]["x-avalon-debug"] == "false"


def test_debug_ausente_nenhum_header_x_avalon_debug(fake: FakeGateway) -> None:
    _novo(fake).chat.completions.create(model="@teste/gpt-4", messages=MENSAGENS)
    assert "x-avalon-debug" not in fake.ultima()["headers"]


def test_debug_true_nenhum_header_x_avalon_debug_mesmo_comportamento_de_ausente(
    fake: FakeGateway,
) -> None:
    cliente = Avalon(api_key="gov_teste", base_url=fake.url, debug=True)
    cliente.chat.completions.create(model="@teste/gpt-4", messages=MENSAGENS)
    assert "x-avalon-debug" not in fake.ultima()["headers"]


def test_metadata_e_debug_false_coexistem_na_mesma_chamada(fake: FakeGateway) -> None:
    """Lacuna apontada na review do node: os dois headers devem sobreviver
    juntos — nem o merge de x-metadata some com o x-avalon-debug, nem
    vice-versa."""
    cliente = Avalon(api_key="gov_teste", base_url=fake.url, metadata={"_user": "fabio"}, debug=False)
    cliente.chat.completions.create(model="@teste/gpt-4", messages=MENSAGENS)
    headers = fake.ultima()["headers"]
    assert headers["x-avalon-debug"] == "false"
    assert json.loads(headers["x-metadata"]) == {"_user": "fabio"}
