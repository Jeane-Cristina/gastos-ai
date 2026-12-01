"""Cálculo do custo estimado de cada chamada."""

import pytest

import precos


def test_calcula_custo_por_milhao_de_tokens(monkeypatch):
    monkeypatch.setitem(precos.PRECOS_POR_MILHAO, "modelo-x", (0.50, 3.00))
    # 1.000 tokens de entrada a US$ 0,50 e 200 de saída a US$ 3,00, por milhão
    assert precos.calcular_custo("modelo-x", 1000, 200) == pytest.approx(0.0011)


def test_modelo_sem_preco_devolve_none():
    assert precos.calcular_custo("modelo-que-nao-esta-na-tabela", 1000, 200) is None
