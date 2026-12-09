"""Fase 1: sugere a categoria de gastos usando o LLM.

Como funciona:
1. Recebe um LOTE de descrições (uma chamada para várias, economiza cota e tempo).
2. Recebe as categorias do próprio usuário: a IA só pode escolher entre elas.
3. Opcionalmente recebe exemplos do histórico do usuário (few-shot) e uma frase
   explicando o que cada categoria significa para ele.
4. Pede SAÍDA ESTRUTURADA (JSON com esquema): o "enum" do esquema impede o modelo
   de inventar uma categoria que o usuário não tem.
5. Confere a resposta mesmo assim (nunca confiar cegamente no modelo).
   Se o JSON vier quebrado, pede de novo UMA vez; se falhar de novo, desiste (503).
"""

import json

from config import TIMEOUT_CATEGORIZACAO_SEGUNDOS
from llm import ErroLLM, gerar_texto
from schemas import ExemploCategoria, ItemCategorizado, RespostaCategorizacao

# Valor que o modelo usa quando nenhuma categoria serve. Vira None na resposta.
NENHUMA = "NENHUMA"

# Quantas vezes pedir de novo quando o JSON vem quebrado (a primeira conta).
TENTATIVAS_JSON = 2

INSTRUCAO_SISTEMA = f"""Você classifica gastos de cartão de crédito de uma pessoa no Brasil.
Cada gasto tem só a descrição que aparece na fatura (nome da loja, às vezes abreviado
ou com códigos, como "Ifd*" para iFood, "Mp *" para Mercado Pago, "Parcela 1/3").
Escolha para cada gasto UMA categoria da lista de categorias da pessoa.
Use exatamente o nome da categoria como está na lista.
Se nenhuma categoria servir, ou se a descrição não der pista suficiente, use "{NENHUMA}".
Em "confianca", dê um número de 0 a 1: quão certo você está da categoria escolhida.
Quando uma categoria tiver explicação, siga a explicação da pessoa, mesmo que o nome sugira outra coisa.
Os exemplos, quando houver, mostram como a pessoa costuma categorizar: siga o padrão dela."""


def montar_esquema(categorias: list[str], quantidade: int) -> dict:
    """Esquema JSON da resposta: uma lista com um item por descrição."""
    return {
        "type": "object",
        "properties": {
            "itens": {
                "type": "array",
                "minItems": quantidade,
                "maxItems": quantidade,
                "items": {
                    "type": "object",
                    "properties": {
                        "indice": {"type": "integer"},
                        "categoria": {"type": "string", "enum": [*categorias, NENHUMA]},
                        "confianca": {"type": "number", "minimum": 0, "maximum": 1},
                    },
                    "required": ["indice", "categoria", "confianca"],
                },
            }
        },
        "required": ["itens"],
    }


def montar_prompt(
    descricoes: list[str],
    categorias: list[str],
    exemplos: list[ExemploCategoria],
    explicacoes: dict[str, str] | None = None,
) -> str:
    # Acha a explicação sem diferenciar maiúsculas/espaços no nome da categoria.
    explicacoes = {k.strip().lower(): v for k, v in (explicacoes or {}).items()}
    partes = ["Categorias da pessoa:"]
    for c in categorias:
        explicacao = explicacoes.get(c.strip().lower())
        partes.append(f"- {c}: {explicacao}" if explicacao else f"- {c}")
    if exemplos:
        partes += ["", "Exemplos de como a pessoa já categorizou:"]
        partes += [f'- "{e.descricao}" -> {e.categoria}' for e in exemplos]
    partes += ["", "Gastos para categorizar (índice: descrição):"]
    partes += [f"{i}: {d}" for i, d in enumerate(descricoes)]
    return "\n".join(partes)


def interpretar_resposta(
    texto: str, descricoes: list[str], categorias: list[str]
) -> list[ItemCategorizado]:
    """Transforma o JSON do modelo em itens, NA MESMA ORDEM das descrições.

    Defesas: categoria fora da lista vira None; índice faltando vira None;
    confiança fora de 0..1 é ajustada.
    """
    try:
        dados = json.loads(texto)
        itens_modelo = dados["itens"]
    except (json.JSONDecodeError, KeyError, TypeError) as falha:
        raise ErroLLM(f"Resposta da categorização não é o JSON esperado: {falha}") from falha

    # Compara sem diferenciar maiúsculas/espaços, mas devolve o nome exato do usuário.
    por_nome = {c.strip().lower(): c for c in categorias}
    por_indice = {}
    for item in itens_modelo:
        try:
            indice = int(item["indice"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= indice < len(descricoes) and indice not in por_indice:
            por_indice[indice] = item

    resultado = []
    for i, descricao in enumerate(descricoes):
        item = por_indice.get(i, {})
        categoria = por_nome.get(str(item.get("categoria", "")).strip().lower())
        try:
            confianca = float(item.get("confianca", 0))
        except (TypeError, ValueError):
            confianca = 0.0
        confianca = min(max(confianca, 0.0), 1.0)
        resultado.append(
            ItemCategorizado(
                descricao=descricao,
                categoria=categoria,
                confianca=confianca if categoria else 0.0,
            )
        )
    return resultado


async def categorizar(
    descricoes: list[str],
    categorias: list[str],
    exemplos: list[ExemploCategoria] | None = None,
    usuario_id: str | None = None,
    explicacoes: dict[str, str] | None = None,
) -> RespostaCategorizacao:
    # Remove categorias repetidas mantendo a ordem (o enum do esquema não aceita repetição).
    categorias = list(dict.fromkeys(c.strip() for c in categorias if c.strip()))
    exemplos = exemplos or []

    for tentativa in range(1, TENTATIVAS_JSON + 1):
        resposta = await gerar_texto(
            montar_prompt(descricoes, categorias, exemplos, explicacoes),
            funcionalidade="categorizacao",
            instrucao_sistema=INSTRUCAO_SISTEMA,
            temperatura=0.0,  # classificação: queremos a resposta mais estável possível
            usuario_id=usuario_id,
            esquema_json=montar_esquema(categorias, len(descricoes)),
            timeout_segundos=TIMEOUT_CATEGORIZACAO_SEGUNDOS,
        )
        try:
            itens = interpretar_resposta(resposta.texto, descricoes, categorias)
            break
        except ErroLLM:
            # O provedor respondeu, mas fora do formato. Diferente de um 503:
            # o retry do llm.py não pega isso, então tentamos de novo aqui.
            if tentativa == TENTATIVAS_JSON:
                raise
            print(f"[categorizacao] JSON inválido na tentativa {tentativa}; pedindo de novo.")

    return RespostaCategorizacao(
        itens=itens,
        modelo=resposta.modelo,
        tokens_entrada=resposta.tokens_entrada,
        tokens_saida=resposta.tokens_saida,
        latencia_ms=resposta.latencia_ms,
        tentativas=resposta.tentativas,
        usou_reserva=resposta.usou_reserva,
    )
