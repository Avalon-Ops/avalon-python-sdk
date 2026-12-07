import json

import pytest
from openai import APIStatusError

from avalonops import Avalon

from .fake_gateway import REQUEST_ID_DO_FAKE, REQUEST_ID_ERRO_500, UUID_INEXISTENTE, FakeGateway


def _novo(fake: FakeGateway) -> Avalon:
    return Avalon(api_key="gov_teste", base_url=fake.url)


def test_envia_o_corpo_exato_sem_peso_e_devolve_o_201(fake: FakeGateway) -> None:
    criado = _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=1)
    ultima = fake.ultima()
    assert ultima["metodo"] == "POST"
    assert ultima["rota"] == "/v1/feedback"
    assert ultima["headers"]["authorization"] == "Bearer gov_teste"
    assert ultima["corpo"] == {"request_id": REQUEST_ID_DO_FAKE, "valor": 1}
    assert criado["logId"] == REQUEST_ID_DO_FAKE


def test_peso_presente_entra_no_corpo(fake: FakeGateway) -> None:
    _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=-1, peso=0.5)
    assert fake.ultima()["corpo"] == {"request_id": REQUEST_ID_DO_FAKE, "valor": -1, "peso": 0.5}


def test_404_chega_cru(fake: FakeGateway) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(request_id=UUID_INEXISTENTE, valor=1)
    assert capturado.value.status_code == 404


def test_valor_fora_da_faixa_nao_e_validado_no_cliente(fake: FakeGateway) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=20)
    assert capturado.value.status_code == 400
    # A prova de que o SDK não validou: o fake RECEBEU valor 20.
    assert fake.ultima()["corpo"]["valor"] == 20


def test_valor_nao_inteiro_fake_recusa_com_400_valor_invalido(fake: FakeGateway) -> None:
    # Fidelidade a validacao.ts (núcleo): valor não-inteiro não é validado no
    # cliente, mas o fake precisa recusar como o gateway real recusaria.
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=0.5)
    assert capturado.value.status_code == 400
    superficie = json.dumps({"body": capturado.value.body, "mensagem": str(capturado.value)})
    assert "valor_invalido" in superficie


def test_valor_nao_inteiro_mensagem_especifica_como_no_nucleo(fake: FakeGateway) -> None:
    # Fix I6 da revisão final ("Logs idênticos à Portkey"): o núcleo passa
    # mensagemAoCliente ESPECÍFICA (a regra em si) para valor_invalido — não
    # mais a genérica de politicaDeForma sem 3º argumento.
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=0.5)
    assert capturado.value.status_code == 400
    body = capturado.value.body
    if isinstance(body, str):
        body = json.loads(body)
    assert body.get("erro", {}).get("codigo") == "valor_invalido"
    assert body.get("erro", {}).get("mensagem") == "valor deve ser um inteiro entre -10 e 10."


def test_valor_float_integral_e_aceito_mas_float_fracionario_e_recusado(fake: FakeGateway) -> None:
    # Fix M1 da revisão final: JSON manda 4.0 → o núcleo (JS) recebe o
    # número 4 e Number.isInteger(4) passa; o fake em Python distinguia
    # int/float na marra (isinstance(valor, int) rejeitava 4.0), recusando o
    # que o gateway real aceitaria. `valor.is_integer()` alinha os dois.
    criado = _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=4.0)
    assert criado["valor"] == 4.0

    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=4.5)
    assert capturado.value.status_code == 400


def test_peso_fora_de_0_1_fake_recusa_com_400_peso_invalido_mensagem_especifica(fake: FakeGateway) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=1, peso=1.5)
    assert capturado.value.status_code == 400
    body = capturado.value.body
    if isinstance(body, str):
        body = json.loads(body)
    assert body.get("erro", {}).get("codigo") == "peso_invalido"
    # Fix I6 da revisão final: mesmo racional do valor_invalido.
    assert body.get("erro", {}).get("mensagem") == "peso deve ser um número entre 0 e 1."


def test_peso_zero_e_aceito(fake: FakeGateway) -> None:
    # soma de pesos zero é "sem amostra", não erro (validacao.ts).
    criado = _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=1, peso=0)
    assert fake.ultima()["corpo"] == {"request_id": REQUEST_ID_DO_FAKE, "valor": 1, "peso": 0}
    assert criado["peso"] == 0


def test_retry_desligado_no_feedback_500_chega_cru_e_contagem_e_um(fake: FakeGateway) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(request_id=REQUEST_ID_ERRO_500, valor=1)
    assert capturado.value.status_code == 500
    assert fake.contagem_feedback() == 1


def test_metadata_presente_entra_no_corpo_campo_a_campo(fake: FakeGateway) -> None:
    _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=4, metadata={"_user": "ana"})
    assert fake.ultima()["corpo"] == {
        "request_id": REQUEST_ID_DO_FAKE,
        "valor": 4,
        "metadata": {"_user": "ana"},
    }


def test_sem_metadata_o_campo_nao_vai_no_corpo(fake: FakeGateway) -> None:
    _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=4)
    assert "metadata" not in fake.ultima()["corpo"]


# Fix M2 da revisão final ("Logs idênticos à Portkey"): o núcleo valida
# `metadata` do feedback via validarMetadataDefault nas duas rotas (objeto
# de strings, até 128 caracteres por valor, 400 metadata_invalida com a
# frase genérica) — o fake em Python não validava nada, e a resposta 201
# não ecoava o campo (o núcleo ecoa).
def test_metadata_invalida_chega_cru_quando_nao_e_objeto_de_strings(fake: FakeGateway) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(
            request_id=REQUEST_ID_DO_FAKE, valor=1, metadata={"origem": 42}  # type: ignore[dict-item]
        )
    assert capturado.value.status_code == 400
    body = capturado.value.body
    if isinstance(body, str):
        body = json.loads(body)
    assert body.get("erro", {}).get("codigo") == "metadata_invalida"
    # metadata_invalida continua com a frase GENÉRICA — Fix I6 só mudou
    # valor_invalido/peso_invalido.
    assert body.get("erro", {}).get("mensagem") == "A requisição não está no formato aceito pela sua organização."


def test_metadata_invalida_chega_cru_quando_valor_excede_128_caracteres(fake: FakeGateway) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=1, metadata={"_user": "a" * 129})
    assert capturado.value.status_code == 400
    superficie = json.dumps({"body": capturado.value.body, "mensagem": str(capturado.value)})
    assert "metadata_invalida" in superficie


def test_resposta_201_ecoa_metadata(fake: FakeGateway) -> None:
    criado = _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=4, metadata={"_user": "ana"})
    assert criado["metadata"] == {"_user": "ana"}


# N3(b) da re-revisão final do Bloco A: o núcleo real SEMPRE devolve
# `metadata` na resposta 201 (objeto vazio quando o campo não veio no
# corpo) — o fake só ecoava quando `metadata` estava presente na requisição,
# omitindo a chave por completo quando ausente.
def test_resposta_201_sempre_tem_metadata_mesmo_quando_ausente_na_requisicao(fake: FakeGateway) -> None:
    criado = _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=4)
    assert "metadata" not in fake.ultima()["corpo"]
    assert criado["metadata"] == {}


def _corpo_do_erro(excecao: APIStatusError) -> dict:
    body = excecao.body
    return json.loads(body) if isinstance(body, str) else body  # type: ignore[return-value]


def test_trace_id_conhecido_manda_trace_id_no_corpo_sem_request_id_e_vira_201(fake: FakeGateway) -> None:
    # RN-TR-07/RN-TR-10: o trace precisa ter sido gravado por uma chamada
    # (x-avalon-trace-id) — como no núcleo, que grava o span raiz.
    cliente = Avalon(api_key="gov_teste", base_url=fake.url, trace_id="trace-conhecido")
    cliente.chat.completions.create(model="@teste/gpt-4", messages=[{"role": "user", "content": "oi"}])
    criado = cliente.feedback.create(trace_id="trace-conhecido", valor=1)
    corpo = fake.ultima()["corpo"]
    assert corpo == {"trace_id": "trace-conhecido", "valor": 1}
    assert "request_id" not in corpo
    assert criado["logId"] == REQUEST_ID_DO_FAKE


def test_request_id_presente_continua_mandando_request_id_sem_trace_id(fake: FakeGateway) -> None:
    _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, valor=1)
    corpo = fake.ultima()["corpo"]
    assert corpo == {"request_id": REQUEST_ID_DO_FAKE, "valor": 1}
    assert "trace_id" not in corpo


def test_os_dois_alvos_juntos_chegam_crus_400_alvo_feedback_invalido(fake: FakeGateway) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(request_id=REQUEST_ID_DO_FAKE, trace_id="trace-x", valor=1)
    assert capturado.value.status_code == 400
    erro = _corpo_do_erro(capturado.value)["erro"]
    assert erro["codigo"] == "alvo_feedback_invalido"
    assert erro["mensagem"] == "A requisição não está no formato aceito pela sua organização."
    assert fake.ultima()["corpo"] == {"request_id": REQUEST_ID_DO_FAKE, "trace_id": "trace-x", "valor": 1}


def test_nenhum_alvo_chega_cru_400_alvo_feedback_invalido(fake: FakeGateway) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(valor=1)
    assert capturado.value.status_code == 400
    assert _corpo_do_erro(capturado.value)["erro"]["codigo"] == "alvo_feedback_invalido"
    assert fake.ultima()["corpo"] == {"valor": 1}


def test_trace_id_desconhecido_e_404_como_request_id_inexistente(fake: FakeGateway) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(trace_id="trace-que-ninguem-gravou", valor=1)
    assert capturado.value.status_code == 404
    erro = _corpo_do_erro(capturado.value)["erro"]
    assert erro["codigo"] == "nao_encontrado"
    assert erro["mensagem"] == "Recurso não encontrado."


def test_trace_id_fora_da_forma_dos_headers_e_400_trace_id_invalido(fake: FakeGateway) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(trace_id="", valor=1)
    assert capturado.value.status_code == 400
    assert _corpo_do_erro(capturado.value)["erro"]["codigo"] == "trace_id_invalido"


# S1 (revisão final do Bloco C): a ordem do núcleo é forma do alvo → valor →
# peso → metadata → busca. O fake respondia o 404 do trace desconhecido ANTES
# de validar o resto — mais falante que o núcleo.
def test_trace_desconhecido_com_valor_invalido_e_400_valor_invalido(fake: FakeGateway) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(trace_id="trace-que-ninguem-gravou", valor=99)
    assert capturado.value.status_code == 400
    assert _corpo_do_erro(capturado.value)["erro"]["codigo"] == "valor_invalido"


@pytest.mark.parametrize(
    ("extra", "codigo"),
    [({"peso": 2}, "peso_invalido"), ({"metadata": {"k": "x" * 129}}, "metadata_invalida")],
)
def test_trace_desconhecido_com_peso_ou_metadata_invalidos_e_400_da_forma(
    fake: FakeGateway, extra: dict, codigo: str
) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(trace_id="trace-que-ninguem-gravou", valor=1, **extra)
    assert capturado.value.status_code == 400
    assert _corpo_do_erro(capturado.value)["erro"]["codigo"] == codigo


def test_request_id_inexistente_com_valor_invalido_e_400_valor_invalido(fake: FakeGateway) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(request_id=UUID_INEXISTENTE, valor=99)
    assert capturado.value.status_code == 400
    assert _corpo_do_erro(capturado.value)["erro"]["codigo"] == "valor_invalido"


# S2 (espelho do N3 do núcleo): a régua do trace_id é ASCII imprimível
# (0x20–0x7E), 1..128 — acento e controle C1 também são fora da forma.
@pytest.mark.parametrize("trace_id", ["café", "a\u0085b"])
def test_trace_id_com_acento_ou_controle_c1_e_400_trace_id_invalido(fake: FakeGateway, trace_id: str) -> None:
    with pytest.raises(APIStatusError) as capturado:
        _novo(fake).feedback.create(trace_id=trace_id, valor=1)
    assert capturado.value.status_code == 400
    assert _corpo_do_erro(capturado.value)["erro"]["codigo"] == "trace_id_invalido"
