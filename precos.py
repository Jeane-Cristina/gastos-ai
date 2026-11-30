"""Preços dos modelos, em dólares por 1 milhão de tokens.

Preencha com os valores da página oficial de preços do Gemini:
https://ai.google.dev/gemini-api/docs/pricing
Os preços mudam: confira de tempos em tempos e anote a data da última conferência.
"""

PRECOS_POR_MILHAO = {
    "gemini-3.6-flash": (0.0, 0.0),
    "gemini-3.5-flash-lite": (0.0, 0.0),
}


def calcular_custo(modelo: str, tokens_entrada: int, tokens_saida: int) -> float | None:
    """Custo estimado em dólares. Devolve None se o modelo não estiver na tabela."""
    precos = PRECOS_POR_MILHAO.get(modelo)
    if precos is None:
        return None
    preco_entrada, preco_saida = precos
    return (tokens_entrada * preco_entrada + tokens_saida * preco_saida) / 1_000_000