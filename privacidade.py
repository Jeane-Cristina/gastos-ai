"""Mascaramento de dados pessoais antes de enviar texto a um provedor de IA.

O provedor (Google, Anthropic...) não precisa saber o CPF, o e-mail ou o telefone
de ninguém para categorizar um gasto. Então trocamos esses dados por marcadores
como [CPF], [EMAIL] e [TELEFONE] antes de o texto sair do nosso servidor.
"""

import re

# E-mail: algo@dominio.com
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

# CPF formatado: 123.456.789-09
_CPF_FORMATADO = re.compile(r"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)")

# Telefones formatados: (62) 99999-8888, +55 62 99999-8888, 62 99999-8888, 99999-8888
_TELEFONE_FORMATADO = re.compile(
    r"(?<!\d)(?:\+?55\s?)?(?:\(\d{2}\)\s?|\d{2}\s)?9?\d{4}-\d{4}(?!\d)"
    r"|(?<!\d)(?:\+?55\s?)?\(\d{2}\)\s?9?\d{4}\s?\d{4}(?!\d)"
)

# Sequências só de dígitos, de 10 a 13 (com ou sem +55 na frente): podem ser CPF ou telefone
_SO_DIGITOS = re.compile(r"(?<![\d.,])\+?\d{10,13}(?![\d.,])")


def _cpf_valido(numeros: str) -> bool:
    """Confere os dois dígitos verificadores do CPF."""
    if len(numeros) != 11 or numeros == numeros[0] * 11:
        return False
    for posicao in (9, 10):
        soma = sum(int(numeros[i]) * (posicao + 1 - i) for i in range(posicao))
        digito = (soma * 10) % 11 % 10
        if digito != int(numeros[posicao]):
            return False
    return True


def _classificar_digitos(trecho: re.Match) -> str:
    """Decide se uma sequência de dígitos é CPF, telefone ou nenhum dos dois."""
    texto = trecho.group(0)
    numeros = texto.lstrip("+")
    if len(numeros) == 11 and _cpf_valido(numeros):
        return "[CPF]"
    sem_ddi = numeros[2:] if numeros.startswith("55") and len(numeros) in (12, 13) else numeros
    if len(sem_ddi) in (10, 11):
        return "[TELEFONE]"
    return texto


def mascarar(texto: str) -> tuple[str, int]:
    """Troca CPF, e-mail e telefone por marcadores.

    Devolve o texto mascarado e quantos dados foram trocados.
    """
    total = 0

    def contar(marcador: str):
        def trocar(trecho: re.Match) -> str:
            nonlocal total
            total += 1
            return marcador
        return trocar

    def contar_digitos(trecho: re.Match) -> str:
        nonlocal total
        resultado = _classificar_digitos(trecho)
        if resultado != trecho.group(0):
            total += 1
        return resultado

    # A ordem importa: primeiro os formatos mais específicos
    texto = _EMAIL.sub(contar("[EMAIL]"), texto)
    texto = _CPF_FORMATADO.sub(contar("[CPF]"), texto)
    texto = _TELEFONE_FORMATADO.sub(contar("[TELEFONE]"), texto)
    texto = _SO_DIGITOS.sub(contar_digitos, texto)
    return texto, total