from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints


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


# ---------- Fase 1: categorização ----------

Descricao = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
NomeCategoria = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
DescricaoCategoria = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ExemploCategoria(BaseModel):
    """Um gasto antigo do usuário, já categorizado. Vira exemplo no prompt (few-shot)."""

    descricao: Descricao
    categoria: NomeCategoria


class PedidoCategorizacao(BaseModel):
    """Corpo da rota /categorizar: várias descrições de uma vez (lote)."""

    descricoes: list[Descricao] = Field(min_length=1, max_length=50)
    # As categorias do PRÓPRIO usuário: a IA só pode escolher entre elas.
    categorias: list[NomeCategoria] = Field(min_length=1, max_length=60)
    exemplos: list[ExemploCategoria] = Field(default_factory=list, max_length=60)
    # Opcional: o que o usuário quer dizer com cada categoria. Ex.:
    # {"Alimentação": "supermercado ou padaria"}. Ajuda quando duas categorias se parecem.
    descricoes_categorias: dict[NomeCategoria, DescricaoCategoria] = Field(
        default_factory=dict, max_length=60
    )


class ItemCategorizado(BaseModel):
    descricao: str
    categoria: str | None  # None = a IA não encontrou uma categoria adequada
    confianca: float  # 0 a 1, informada pelo próprio modelo


class RespostaCategorizacao(BaseModel):
    itens: list[ItemCategorizado]
    modelo: str
    tokens_entrada: int
    tokens_saida: int
    latencia_ms: int
    tentativas: int
    usou_reserva: bool


class ItemFeedbackCategorizacao(BaseModel):
    """Um gasto importado: o que foi sugerido e o que o usuário confirmou."""

    descricao: Descricao
    sugerida: NomeCategoria | None = None
    escolhida: NomeCategoria
    confianca: float | None = Field(default=None, ge=0, le=1)
    # De onde veio a sugestão: histórico igual, IA ou histórico parecido.
    origem: str = Field(pattern=r"^(historico|ia|historico_parecido)$")


class PedidoFeedbackCategorizacao(BaseModel):
    itens: list[ItemFeedbackCategorizacao] = Field(min_length=1, max_length=500)
