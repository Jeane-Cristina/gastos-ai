from pydantic import BaseModel


class PerguntaTeste(BaseModel):
    """Corpo da requisição da rota de teste."""

    texto: str


class RespostaLLM(BaseModel):
    """O que a função única do LLM devolve para o resto do código."""

    texto: str
    modelo: str
    tokens_entrada: int
    tokens_saida: int
    latencia_ms: int
    tentativas: int
    usou_reserva: bool
