"""Rotas HTTP: chave interna, usuário, validação e tratamento de erros.

Sem banco: o consentimento e o limite são simulados com monkeypatch.
"""

import os

import pytest

import llm
from conftest import CHAVE, cabecalhos, erro_api

PEDIDO = {"prompt": "Quanto gastei com Lazer?", "funcionalidade": "chat"}


def test_health_nao_precisa_de_chave(cliente):
    assert cliente.get("/health").json() == {"status": "ok"}


def test_sem_chave_interna_da_401(cliente):
    assert cliente.post("/gerar", json=PEDIDO, headers={"X-Usuario-Id": "7"}).status_code == 401


def test_chave_interna_errada_da_401(cliente):
    resposta = cliente.post(
        "/gerar", json=PEDIDO, headers={"X-Chave-Interna": "errada", "X-Usuario-Id": "7"}
    )
    assert resposta.status_code == 401


def test_sem_usuario_da_400(cliente):
    assert cliente.post("/gerar", json=PEDIDO, headers={"X-Chave-Interna": CHAVE}).status_code == 400


def test_usuario_invalido_da_400(cliente):
    assert cliente.post("/gerar", json=PEDIDO, headers=cabecalhos("abc")).status_code == 400


def test_funcionalidade_invalida_da_422(cliente):
    pedido = {**PEDIDO, "funcionalidade": "Chat Grande!"}
    assert cliente.post("/gerar", json=pedido, headers=cabecalhos()).status_code == 422


def test_gerar_responde_e_repassa_a_instrucao_de_sistema(cliente, provedor, consentido):
    pedido = {**PEDIDO, "instrucao_sistema": "Responda em uma frase."}
    resposta = cliente.post("/gerar", json=pedido, headers=cabecalhos())
    assert resposta.status_code == 200
    assert resposta.json()["texto"] == "ok"
    assert provedor.chamadas[0][2] == "Responda em uma frase."


def test_ia_fora_do_ar_da_503_com_mensagem_clara(cliente, provedor, consentido):
    provedor.sequencia = [erro_api(400)]
    resposta = cliente.post("/gerar", json=PEDIDO, headers=cabecalhos())
    assert resposta.status_code == 503
    assert "indisponível" in resposta.json()["detail"]


def test_sem_consentimento_da_403_e_nao_chama_a_ia(cliente, provedor, monkeypatch):
    async def sem_aceite(usuario_id):
        return None

    monkeypatch.setattr(llm, "obter_consentimento", sem_aceite)
    resposta = cliente.post("/gerar", json=PEDIDO, headers=cabecalhos())
    assert resposta.status_code == 403
    assert resposta.json()["codigo"] == "consentimento_necessario"
    assert provedor.chamadas == []


def test_limite_atingido_da_429_e_nao_chama_a_ia(cliente, provedor, consentido, monkeypatch):
    async def no_limite(usuario_id):
        return 3

    monkeypatch.setattr(llm, "contar_respostas_24h", no_limite)
    resposta = cliente.post("/gerar", json=PEDIDO, headers=cabecalhos())
    assert resposta.status_code == 429
    assert provedor.chamadas == []


@pytest.mark.skipif(bool(os.environ.get("TEST_DATABASE_URL")), reason="só vale sem banco")
def test_sem_banco_o_consentimento_falha_fechado(cliente, provedor):
    # Sem banco não dá para conferir o consentimento: a chamada é bloqueada (503)
    resposta = cliente.post("/gerar", json=PEDIDO, headers=cabecalhos())
    assert resposta.status_code == 503
    assert provedor.chamadas == []
