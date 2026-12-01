from datetime import datetime

from pydantic import BaseModel, Field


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


class PedidoGeracao(BaseModel):
    """Corpo da rota /gerar: o que o back .NET manda para o LLM responder."""

    prompt: str = Field(min_length=1, max_length=20000)
    # Quem está pedindo, em letras minúsculas: "chat", "categorizacao"... Vai para o registro de custo.
    funcionalidade: str = Field(pattern=r"^[a-z_]{2,40}$")
    instrucao_sistema: str | None = Field(default=None, max_length=5000)
    temperatura: float | None = Field(default=None, ge=0, le=2)


class EstadoConsentimento(BaseModel):
    """Se o usuário pode usar a IA e qual versão do termo ele aceitou."""

    aceito: bool  # True só se aceitou a versão ATUAL do termo
    versao_atual: str
    versao_aceita: str | None = None
    aceito_em: datetime | None = None


class PedidoConsentimento(BaseModel):
    """Aceite do termo. A versão confirma que o usuário viu o texto atual."""

    versao: str
