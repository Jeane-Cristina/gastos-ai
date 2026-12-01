"""Mascaramento de dados pessoais antes de enviar ao provedor."""

import pytest

from privacidade import _cpf_valido, mascarar


@pytest.mark.parametrize(
    "original, esperado",
    [
        ("Pix para joao.silva+gastos@gmail.com", "Pix para [EMAIL]"),
        ("Transferência CPF 123.456.789-09", "Transferência CPF [CPF]"),
        ("Pagamento para 52998224725", "Pagamento para [CPF]"),
        ("Liguei pro 62999998888 pra cobrar", "Liguei pro [TELEFONE] pra cobrar"),
        ("Contato (62) 99999-8888", "Contato [TELEFONE]"),
        ("Contato +55 62 99999-8888", "Contato [TELEFONE]"),
        ("Contato 62 3333-4444", "Contato [TELEFONE]"),
        ("Whats 99999-8888", "Whats [TELEFONE]"),
        ("+5562999998888 pix", "[TELEFONE] pix"),
    ],
)
def test_mascara_dados_pessoais(original, esperado):
    texto, total = mascarar(original)
    assert texto == esperado
    assert total == 1


@pytest.mark.parametrize(
    "texto",
    [
        "Mercado R$ 1.234,56 dia 30/11/2026",
        "Cartão final 1234, parcela 3/10",
        "Uber 25,90",
        "Boleto código 12345",
        "Aluguel 1500.00",
    ],
)
def test_nao_mexe_em_valores_datas_e_numeros_comuns(texto):
    assert mascarar(texto) == (texto, 0)


def test_conta_varios_dados_na_mesma_frase():
    texto, total = mascarar("Pix 52998224725 para ana@x.com tel (62) 99999-8888")
    assert texto == "Pix [CPF] para [EMAIL] tel [TELEFONE]"
    assert total == 3


def test_validacao_do_cpf():
    assert _cpf_valido("52998224725")
    assert not _cpf_valido("52998224724")  # dígito verificador errado
    assert not _cpf_valido("11111111111")  # todos os dígitos iguais
