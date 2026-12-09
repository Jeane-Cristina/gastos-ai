"""Fase 1: categorização com saída estruturada.

O provedor falso devolve o JSON que o Gemini devolveria; os testes conferem
o prompt, o esquema enviado e as defesas contra respostas ruins.
"""

import asyncio
import json

import pytest

import categorizacao
from conftest import cabecalhos, resposta_ok
from llm import ErroLLM
from schemas import ExemploCategoria

CATEGORIAS = ["Alimentação", "Alimentação (Lazer)", "Gasolina"]


def json_itens(*itens):
    return resposta_ok(json.dumps({"itens": [dict(zip(("indice", "categoria", "confianca"), i)) for i in itens]}))


def categorizar(descricoes, categorias=CATEGORIAS, exemplos=None):
    return asyncio.run(categorizacao.categorizar(descricoes, categorias, exemplos))


def test_devolve_na_ordem_das_descricoes(provedor):
    # O modelo respondeu fora de ordem: a resposta volta na ordem do pedido.
    provedor.sequencia = [json_itens((1, "Gasolina", 0.9), (0, "Alimentação", 0.8))]
    resposta = categorizar(["Supermercados Brasil", "Posto Hum"])
    assert [i.categoria for i in resposta.itens] == ["Alimentação", "Gasolina"]
    assert [i.descricao for i in resposta.itens] == ["Supermercados Brasil", "Posto Hum"]
    assert resposta.itens[1].confianca == 0.9


def test_envia_esquema_com_enum_das_categorias(provedor):
    provedor.sequencia = [json_itens((0, "Gasolina", 0.9))]
    categorizar(["Posto Hum"])
    config = provedor.configs[0]
    assert config.response_mime_type == "application/json"
    assert config.temperature == 0.0
    enum = config.response_json_schema["properties"]["itens"]["items"]["properties"]["categoria"]["enum"]
    assert enum == [*CATEGORIAS, categorizacao.NENHUMA]


def test_nenhuma_vira_none(provedor):
    provedor.sequencia = [json_itens((0, "NENHUMA", 0.7))]
    item = categorizar(["Dgg"]).itens[0]
    assert item.categoria is None and item.confianca == 0.0


def test_categoria_inventada_vira_none(provedor):
    # Mesmo com o enum, nunca confiamos cegamente no modelo.
    provedor.sequencia = [json_itens((0, "Restaurantes", 0.95))]
    assert categorizar(["Outback"]).itens[0].categoria is None


def test_aceita_diferenca_de_maiusculas_e_devolve_nome_do_usuario(provedor):
    provedor.sequencia = [json_itens((0, " gasolina ", 0.9))]
    assert categorizar(["Posto Hum"]).itens[0].categoria == "Gasolina"


def test_indice_faltando_vira_none(provedor):
    provedor.sequencia = [json_itens((0, "Gasolina", 0.9))]
    resposta = categorizar(["Posto Hum", "Subway"])
    assert resposta.itens[1].categoria is None


def test_confianca_fora_do_intervalo_e_ajustada(provedor):
    provedor.sequencia = [json_itens((0, "Gasolina", 7))]
    assert categorizar(["Posto Hum"]).itens[0].confianca == 1.0


def test_json_invalido_pede_de_novo_uma_vez(provedor):
    provedor.sequencia = [resposta_ok("isto não é JSON"), json_itens((0, "Gasolina", 0.9))]
    assert categorizar(["Posto Hum"]).itens[0].categoria == "Gasolina"
    assert len(provedor.chamadas) == 2


def test_json_invalido_duas_vezes_vira_erro_llm(provedor):
    provedor.sequencia = [resposta_ok("isto não é JSON"), resposta_ok("{quebrado")]
    with pytest.raises(ErroLLM):
        categorizar(["Posto Hum"])
    assert len(provedor.chamadas) == 2


def test_exemplos_entram_no_prompt(provedor):
    provedor.sequencia = [json_itens((0, "Alimentação (Lazer)", 0.9))]
    exemplos = [ExemploCategoria(descricao="Duo Gelatto", categoria="Alimentação (Lazer)")]
    categorizar(["Weq*Duo Gelatto"], exemplos=exemplos)
    _, prompt, instrucao = provedor.chamadas[0]
    assert '"Duo Gelatto" -> Alimentação (Lazer)' in prompt
    assert "0: Weq*Duo Gelatto" in prompt
    assert "categorias da pessoa" in instrucao


def test_categorias_repetidas_sao_removidas(provedor):
    provedor.sequencia = [json_itens((0, "Gasolina", 0.9))]
    categorizar(["Posto Hum"], categorias=["Gasolina", "Gasolina ", "Lazer"])
    enum = provedor.configs[0].response_json_schema["properties"]["itens"]["items"]["properties"]["categoria"]["enum"]
    assert enum == ["Gasolina", "Lazer", categorizacao.NENHUMA]


# ---------- rota HTTP ----------

PEDIDO = {"descricoes": ["Posto Hum"], "categorias": CATEGORIAS}


def test_rota_categorizar(cliente, provedor, consentido):
    provedor.sequencia = [json_itens((0, "Gasolina", 0.9))]
    resposta = cliente.post("/categorizar", json=PEDIDO, headers=cabecalhos())
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["itens"] == [{"descricao": "Posto Hum", "categoria": "Gasolina", "confianca": 0.9}]
    assert corpo["usou_reserva"] is False


def test_rota_sem_chave_da_401(cliente):
    assert cliente.post("/categorizar", json=PEDIDO, headers={"X-Usuario-Id": "7"}).status_code == 401


@pytest.mark.parametrize(
    "pedido",
    [
        {"descricoes": [], "categorias": CATEGORIAS},
        {"descricoes": ["x"] * 51, "categorias": CATEGORIAS},
        {"descricoes": ["Posto Hum"], "categorias": []},
        {"descricoes": ["   "], "categorias": CATEGORIAS},
    ],
)
def test_rota_valida_o_pedido(cliente, pedido):
    assert cliente.post("/categorizar", json=pedido, headers=cabecalhos()).status_code == 422


def test_explicacoes_das_categorias_entram_no_prompt(provedor):
    provedor.sequencia = [json_itens((0, "Alimentação", 0.9))]
    explicacoes = {"alimentação ": "supermercado ou padaria"}  # acha mesmo com maiúscula/espaço diferente
    asyncio.run(categorizacao.categorizar(["Pada Paes"], CATEGORIAS, explicacoes=explicacoes))
    _, prompt, _ = provedor.chamadas[0]
    assert "- Alimentação: supermercado ou padaria" in prompt
    assert "- Gasolina\n" in prompt  # categoria sem explicação continua só com o nome


def test_rota_aceita_descricoes_das_categorias(cliente, provedor, consentido):
    provedor.sequencia = [json_itens((0, "Alimentação", 0.9))]
    pedido = {**PEDIDO, "descricoes_categorias": {"Alimentação": "supermercado ou padaria"}}
    assert cliente.post("/categorizar", json=pedido, headers=cabecalhos()).status_code == 200
    _, prompt, _ = provedor.chamadas[0]
    assert "supermercado ou padaria" in prompt



# ---------- feedback ----------

FEEDBACK = {
    "itens": [
        {"descricao": "Posto Hum", "sugerida": "Gasolina", "escolhida": "Gasolina", "confianca": 0.95, "origem": "ia"},
        {"descricao": "Big Lar", "sugerida": "Saúde", "escolhida": "Presentes", "confianca": 0.6, "origem": "ia"},
    ]
}


def test_feedback_sem_banco_responde_204_sem_gravar(cliente):
    assert cliente.post("/categorizar/feedback", json=FEEDBACK, headers=cabecalhos()).status_code == 204


@pytest.mark.parametrize("origem", ["chute", ""])
def test_feedback_com_origem_invalida_da_422(cliente, origem):
    pedido = {"itens": [{**FEEDBACK["itens"][0], "origem": origem}]}
    assert cliente.post("/categorizar/feedback", json=pedido, headers=cabecalhos()).status_code == 422


def test_feedback_sem_chave_da_401(cliente):
    assert cliente.post("/categorizar/feedback", json=FEEDBACK, headers={"X-Usuario-Id": "7"}).status_code == 401
