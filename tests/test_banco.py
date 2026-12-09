"""Testes com um PostgreSQL de verdade: consentimento, limite, registro e retenção.

Só rodam com a variável TEST_DATABASE_URL apontando para um banco de TESTE
(no GitHub Actions, um PostgreSQL criado só para o CI). Nunca use o banco real.
"""

import os

import pytest

import db
from conftest import VERSAO_TERMO, cabecalhos

pytestmark = [
    pytest.mark.banco,
    pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="sem TEST_DATABASE_URL"),
]

PEDIDO = {"prompt": "Quanto gastei com Lazer?", "funcionalidade": "chat"}


@pytest.fixture
def banco(cliente):
    """Cliente com as tabelas limpas antes de cada teste."""
    cliente.portal.call(db._pool.execute, "TRUNCATE chamadas_llm, consentimentos_ia, feedback_categorizacao")
    return cliente


def aceitar(c, usuario="7"):
    return c.post("/consentimento", json={"versao": VERSAO_TERMO}, headers=cabecalhos(usuario))


def sql(c, comando, *args):
    return c.portal.call(db._pool.fetchval, comando, *args)


def test_fluxo_de_consentimento(banco, provedor):
    estado = banco.get("/consentimento", headers=cabecalhos()).json()
    assert estado["aceito"] is False and estado["versao_atual"] == VERSAO_TERMO

    assert banco.post("/gerar", json=PEDIDO, headers=cabecalhos()).status_code == 403
    assert aceitar(banco).status_code == 204
    assert banco.get("/consentimento", headers=cabecalhos()).json()["aceito"] is True
    assert banco.post("/gerar", json=PEDIDO, headers=cabecalhos()).status_code == 200

    assert banco.delete("/consentimento", headers=cabecalhos()).status_code == 204
    assert banco.post("/gerar", json=PEDIDO, headers=cabecalhos()).status_code == 403


def test_aceite_de_versao_antiga_e_recusado(banco):
    resposta = banco.post("/consentimento", json={"versao": "versao-velha"}, headers=cabecalhos())
    assert resposta.status_code == 409


def test_termo_atualizado_exige_novo_aceite(banco, provedor):
    aceitar(banco)
    sql(banco, "UPDATE consentimentos_ia SET versao_termo = 'versao-velha'")
    assert banco.post("/gerar", json=PEDIDO, headers=cabecalhos()).status_code == 403


def test_registra_cada_chamada_com_o_usuario(banco, provedor):
    aceitar(banco)
    banco.post("/gerar", json=PEDIDO, headers=cabecalhos())
    assert sql(banco, "SELECT usuario_id FROM chamadas_llm WHERE sucesso") == "7"
    assert sql(banco, "SELECT funcionalidade FROM chamadas_llm") == "chat"


def test_limite_diario_por_usuario(banco, provedor):
    aceitar(banco, "7")
    aceitar(banco, "8")
    codigos = [banco.post("/gerar", json=PEDIDO, headers=cabecalhos("7")).status_code for _ in range(4)]
    assert codigos == [200, 200, 200, 429]  # limite de teste: 3 por dia
    assert len(provedor.chamadas) == 3  # o 4º pedido nem chegou ao provedor
    assert banco.post("/gerar", json=PEDIDO, headers=cabecalhos("8")).status_code == 200


def test_respostas_com_mais_de_24h_nao_contam(banco, provedor):
    aceitar(banco)
    for _ in range(3):
        banco.post("/gerar", json=PEDIDO, headers=cabecalhos())
    sql(banco, "UPDATE chamadas_llm SET criado_em = now() - interval '25 hours'")
    assert banco.post("/gerar", json=PEDIDO, headers=cabecalhos()).status_code == 200


def test_retencao_apaga_so_registros_antigos(banco):
    sql(
        banco,
        """INSERT INTO chamadas_llm (funcionalidade, modelo, tentativa, latencia_ms, sucesso, criado_em)
           VALUES ('chat', 'm', 1, 1, true, now() - interval '100 days'),
                  ('chat', 'm', 1, 1, true, now() - interval '10 days')""",
    )
    apagados = banco.portal.call(db.apagar_registros_antigos, 90)
    assert apagados == 1
    assert sql(banco, "SELECT count(*) FROM chamadas_llm") == 1



FEEDBACK = {
    "itens": [
        {"descricao": "Posto Hum", "sugerida": "Gasolina", "escolhida": "gasolina", "confianca": 0.95, "origem": "ia"},
        {"descricao": "Pix 52998224725", "sugerida": "Saúde", "escolhida": "Presentes", "confianca": 0.6, "origem": "ia"},
        {"descricao": "Loja nova", "escolhida": "Lazer", "origem": "historico_parecido"},
    ]
}


def test_feedback_grava_com_aceite_e_mascara(banco):
    aceitar(banco)
    assert banco.post("/categorizar/feedback", json=FEEDBACK, headers=cabecalhos()).status_code == 204
    assert sql(banco, "SELECT count(*) FROM feedback_categorizacao") == 3
    # "gasolina" x "Gasolina": mesma categoria, conta como aceita
    assert sql(banco, "SELECT aceitou FROM feedback_categorizacao WHERE sugerida = 'Gasolina'") is True
    assert sql(banco, "SELECT aceitou FROM feedback_categorizacao WHERE escolhida = 'Presentes'") is False
    assert sql(banco, "SELECT aceitou FROM feedback_categorizacao WHERE sugerida IS NULL") is False
    # o CPF não fica guardado
    assert sql(banco, "SELECT descricao FROM feedback_categorizacao WHERE escolhida = 'Presentes'") == "Pix [CPF]"


def test_feedback_sem_aceite_nao_grava(banco):
    assert banco.post("/categorizar/feedback", json=FEEDBACK, headers=cabecalhos()).status_code == 204
    assert sql(banco, "SELECT count(*) FROM feedback_categorizacao") == 0


def test_retencao_tambem_apaga_feedback_antigo(banco):
    sql(
        banco,
        """INSERT INTO feedback_categorizacao
               (usuario_id, descricao, escolhida, origem, aceitou, criado_em)
           VALUES ('7', 'a', 'Lazer', 'ia', true, now() - interval '100 days'),
                  ('7', 'b', 'Lazer', 'ia', true, now() - interval '10 days')""",
    )
    assert banco.portal.call(db.apagar_registros_antigos, 90) == 1
    assert sql(banco, "SELECT count(*) FROM feedback_categorizacao") == 1
