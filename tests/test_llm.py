"""Retry, backoff, timeout e fallback da função única que chama o LLM.

Aqui gerar_texto é chamada direto, sem usuario_id: o consentimento e o limite
(que dependem do banco) ficam para os testes da API e do banco.
"""

import asyncio

import pytest

import llm
from conftest import DEMORA, erro_api, resposta_ok


def gerar(prompt="Em qual categoria fica um Uber?"):
    return asyncio.run(llm.gerar_texto(prompt, funcionalidade="teste"))


def modelos_chamados(provedor):
    return [modelo for modelo, _, _ in provedor.chamadas]


def test_sucesso_na_primeira_tentativa(provedor):
    resposta = gerar()
    assert resposta.texto == "ok"
    assert resposta.tentativas == 1
    assert resposta.usou_reserva is False
    assert resposta.tokens_entrada == 10 and resposta.tokens_saida == 5


def test_erro_temporario_tenta_de_novo_no_mesmo_modelo(provedor):
    provedor.sequencia = [erro_api(503), resposta_ok()]
    resposta = gerar()
    assert modelos_chamados(provedor) == ["modelo-principal", "modelo-principal"]
    assert resposta.tentativas == 2 and resposta.usou_reserva is False


def test_429_tambem_e_temporario(provedor):
    provedor.sequencia = [erro_api(429), resposta_ok()]
    assert gerar().tentativas == 2


def test_principal_esgotado_vai_para_o_reserva(provedor):
    provedor.sequencia = [erro_api(503)] * 3 + [resposta_ok()]
    resposta = gerar()
    assert modelos_chamados(provedor) == ["modelo-principal"] * 3 + ["modelo-reserva"]
    assert resposta.modelo == "modelo-reserva"
    assert resposta.usou_reserva is True and resposta.tentativas == 4


def test_modelo_inexistente_vai_direto_para_o_reserva(provedor):
    provedor.sequencia = [erro_api(404), resposta_ok()]
    resposta = gerar()
    assert modelos_chamados(provedor) == ["modelo-principal", "modelo-reserva"]
    assert resposta.usou_reserva is True


def test_timeout_conta_como_erro_temporario(provedor):
    provedor.sequencia = [DEMORA, resposta_ok()]
    assert gerar().tentativas == 2


def test_erro_permanente_nao_tenta_de_novo(provedor):
    provedor.sequencia = [erro_api(400)]
    with pytest.raises(llm.ErroLLM):
        gerar()
    assert len(provedor.chamadas) == 1


def test_todos_falhando_levanta_erro_depois_de_todas_as_tentativas(provedor):
    provedor.sequencia = [erro_api(503)] * 6
    with pytest.raises(llm.ErroLLM):
        gerar()
    assert len(provedor.chamadas) == 6  # 3 no principal + 3 no reserva


def test_mascara_o_prompt_antes_de_enviar(provedor):
    gerar("Pix para o CPF 529.982.247-25")
    _, prompt_enviado, _ = provedor.chamadas[0]
    assert "529.982.247-25" not in prompt_enviado
    assert "[CPF]" in prompt_enviado


def test_backoff_dobra_a_cada_tentativa(monkeypatch):
    monkeypatch.setattr(llm, "ESPERA_BASE_SEGUNDOS", 1.0)
    for tentativa, base in [(1, 1), (2, 2), (3, 4)]:
        espera = llm._tempo_de_espera(tentativa)
        assert base <= espera <= base + 1  # backoff + jitter de até 1 espera base


def test_timeout_personalizado_por_chamada(provedor):
    # A categorização usa um timeout próprio (maior); aqui um bem curto prova que ele é respeitado.
    provedor.sequencia = [DEMORA] * 6
    with pytest.raises(llm.ErroLLM):
        asyncio.run(llm.gerar_texto("oi", funcionalidade="teste", timeout_segundos=0.05))
    assert len(provedor.chamadas) == 6  # 3 no principal + 3 no reserva, todas por timeout
