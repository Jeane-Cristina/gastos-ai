import asyncio
import random
import time

import httpx
from google import genai
from google.genai import errors, types

from config import (
    ESPERA_BASE_SEGUNDOS,
    GEMINI_API_KEY,
    LIMITE_RESPOSTAS_POR_DIA,
    MAX_TENTATIVAS,
    MODELO_PRINCIPAL,
    MODELO_RESERVA,
    TEMPERATURA_PADRAO,
    TIMEOUT_SEGUNDOS,
    VERSAO_TERMO_IA,
)
from db import BancoIndisponivel, contar_respostas_24h, obter_consentimento, registrar_chamada
from precos import calcular_custo
from privacidade import mascarar
from schemas import RespostaLLM

_cliente = genai.Client(api_key=GEMINI_API_KEY)

CODIGOS_TEMPORARIOS = {429, 500, 502, 503, 504}

class ErroLLM(Exception):
    """Nenhum modelo conseguiu responder."""


class LimiteExcedido(Exception):
    """O usuário já recebeu o máximo de respostas permitido nas últimas 24 horas."""


class ConsentimentoNecessario(Exception):
    """O usuário não aceitou o termo de uso da IA (ou aceitou uma versão antiga)."""


async def _verificar_consentimento(usuario_id: str | None) -> None:
    """Só deixa chamar a IA quem aceitou a versão atual do termo.

    Falha FECHADA: se o banco estiver fora e não der para conferir, a chamada é barrada.
    (O limite diário faz o contrário, falha aberta, porque é só proteção de cota;
    o consentimento é uma regra de privacidade.)
    """
    if not usuario_id:
        return
    try:
        consentimento = await obter_consentimento(usuario_id)
    except BancoIndisponivel as falha:
        raise ErroLLM(f"Não foi possível verificar o consentimento: {falha}") from falha
    if consentimento is None or consentimento["versao_termo"] != VERSAO_TERMO_IA:
        raise ConsentimentoNecessario(
            f"Usuário {usuario_id} sem consentimento para a versão {VERSAO_TERMO_IA} do termo."
        )


async def _verificar_limite(usuario_id: str | None) -> None:
    """Barra o usuário que passou do limite diário, ANTES de gastar a cota do provedor."""
    if not usuario_id or LIMITE_RESPOSTAS_POR_DIA <= 0:
        return
    usadas = await contar_respostas_24h(usuario_id)
    if usadas is None:
        # Sem banco não dá para contar. Deixamos passar (falha aberta): o registro é
        # "melhor esforço" e um problema nele não pode tirar a IA do ar para todos.
        return
    if usadas >= LIMITE_RESPOSTAS_POR_DIA:
        raise LimiteExcedido(
            f"Usuário {usuario_id} já recebeu {usadas} resposta(s) nas últimas 24 horas."
        )


def _eh_temporario(erro: Exception) -> bool:
    """Timeout, falha de rede ou 429/5xx: vale tentar de novo."""
    if isinstance(erro, (TimeoutError, httpx.TransportError)):
        return True
    return isinstance(erro, errors.APIError) and erro.code in CODIGOS_TEMPORARIOS


def _modelo_inexistente(erro: Exception) -> bool:
    """404: o modelo não existe (por exemplo, foi aposentado). Não adianta repetir."""
    return isinstance(erro, errors.APIError) and erro.code == 404


def _descrever_erro(erro: Exception) -> str:
    """Texto curto do erro para guardar na tabela (ex.: 'APIError 503', 'TimeoutError')."""
    if isinstance(erro, errors.APIError):
        return f"APIError {erro.code}"
    return type(erro).__name__


def _tempo_de_espera(tentativa: int) -> float:
    """Backoff exponencial (1 s, 2 s, 4 s...) mais um jitter aleatório."""
    backoff = ESPERA_BASE_SEGUNDOS * (2 ** (tentativa - 1))
    jitter = random.uniform(0, ESPERA_BASE_SEGUNDOS)
    return backoff + jitter


async def _chamar_modelo(
    modelo: str,
    prompt: str,
    instrucao_sistema: str | None,
    temperatura: float,
    esquema_json: dict | None = None,
    timeout_segundos: float = TIMEOUT_SEGUNDOS,
):
    """Uma única chamada a um modelo, com tempo máximo de espera.

    Com `esquema_json`, pede SAÍDA ESTRUTURADA: o modelo é obrigado a responder
    um JSON naquele formato (em vez de texto livre).
    """
    saida_estruturada = {}
    if esquema_json is not None:
        saida_estruturada = {
            "response_mime_type": "application/json",
            "response_json_schema": esquema_json,
        }
    return await asyncio.wait_for(
        _cliente.aio.models.generate_content(
            model=modelo,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=temperatura,
                system_instruction=instrucao_sistema,
                **saida_estruturada,
            ),
        ),
        timeout=timeout_segundos,
    )


async def gerar_texto(
    prompt: str,
    funcionalidade: str,
    instrucao_sistema: str | None = None,
    temperatura: float = TEMPERATURA_PADRAO,
    usuario_id: str | None = None,
    esquema_json: dict | None = None,
    timeout_segundos: float | None = None,
) -> RespostaLLM:
    """A ÚNICA função do projeto que chama o LLM.

    Tenta o modelo principal e, se ele falhar, o reserva. Erros temporários
    são repetidos com backoff exponencial e jitter; erros permanentes param na hora.
    Antes de enviar, mascara CPF, e-mail e telefone do prompt.
    Cada chamada, com sucesso ou erro, vira uma linha na tabela chamadas_llm.
    `funcionalidade` diz quem pediu (ex.: "teste", "categorizacao", "assistente").
    `esquema_json` (opcional) pede a resposta em JSON nesse formato (saída estruturada).
    `timeout_segundos` (opcional) troca o tempo máximo padrão de cada tentativa.
    """
    await _verificar_consentimento(usuario_id)
    await _verificar_limite(usuario_id)

    prompt, _ = mascarar(prompt)

    timeout = timeout_segundos or TIMEOUT_SEGUNDOS
    modelos = [MODELO_PRINCIPAL] + ([MODELO_RESERVA] if MODELO_RESERVA else [])
    inicio = time.perf_counter()
    tentativas = 0
    ultimo_erro: Exception | None = None

    for modelo in modelos:
        for tentativa in range(1, MAX_TENTATIVAS + 1):
            tentativas += 1
            inicio_chamada = time.perf_counter()
            try:
                resposta = await _chamar_modelo(
                    modelo, prompt, instrucao_sistema, temperatura, esquema_json, timeout
                )
            except Exception as erro:
                ultimo_erro = erro
                await registrar_chamada(
                    funcionalidade=funcionalidade,
                    modelo=modelo,
                    tentativa=tentativas,
                    tokens_entrada=0,
                    tokens_saida=0,
                    custo_usd=None,
                    latencia_ms=int((time.perf_counter() - inicio_chamada) * 1000),
                    sucesso=False,
                    erro=_descrever_erro(erro),
                    usuario_id=usuario_id,
                )

                if _modelo_inexistente(erro):
                    break

                if not _eh_temporario(erro):
                    raise ErroLLM(f"Erro permanente no modelo {modelo}: {erro}") from erro

                if tentativa < MAX_TENTATIVAS:
                    await asyncio.sleep(_tempo_de_espera(tentativa))
                continue

            uso = resposta.usage_metadata
            tokens_entrada = (uso.prompt_token_count or 0) if uso else 0
            tokens_saida = (uso.candidates_token_count or 0) if uso else 0

            await registrar_chamada(
                funcionalidade=funcionalidade,
                modelo=modelo,
                tentativa=tentativas,
                tokens_entrada=tokens_entrada,
                tokens_saida=tokens_saida,
                custo_usd=calcular_custo(modelo, tokens_entrada, tokens_saida),
                latencia_ms=int((time.perf_counter() - inicio_chamada) * 1000),
                sucesso=True,
                usuario_id=usuario_id,
            )

            return RespostaLLM(
                texto=resposta.text or "",
                modelo=modelo,
                tokens_entrada=tokens_entrada,
                tokens_saida=tokens_saida,
                latencia_ms=int((time.perf_counter() - inicio) * 1000),
                tentativas=tentativas,
                usou_reserva=modelo != MODELO_PRINCIPAL,
            )

    raise ErroLLM(
        f"Nenhum modelo respondeu após {tentativas} tentativa(s). Último erro: {ultimo_erro}"
    ) from ultimo_erro