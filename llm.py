import time
import asyncio
import random

import httpx
from google import genai
from google.genai import errors, types

from config import (
    ESPERA_BASE_SEGUNDOS,
    GEMINI_API_KEY,
    MAX_TENTATIVAS,
    MODELO_PRINCIPAL,
    MODELO_RESERVA,
    TEMPERATURA_PADRAO,
    TIMEOUT_SEGUNDOS,
)
from schemas import RespostaLLM

_cliente = genai.Client(api_key=GEMINI_API_KEY)

CODIGOS_TEMPORARIOS = {429, 500, 502, 503, 504}
class ErroLLM(Exception):
    """Nenhum modelo conseguiu responder."""

def _eh_temporario(erro: Exception) -> bool:
    """Timeout, falha de rede ou 429/5xx: vale tentar de novo."""
    if isinstance(erro, (TimeoutError, httpx.TransportError)):
        return True
    return isinstance(erro, errors.APIError) and erro.code in CODIGOS_TEMPORARIOS

def _modelo_inexistente(erro: Exception) -> bool:
    """404: o modelo não existe (por exemplo, foi aposentado). Não adianta repetir."""
    return isinstance(erro, errors.APIError) and erro.code == 404

def _tempo_de_espera(tentativa: int) -> float:
    """Backoff exponencial (1 s, 2 s, 4 s...) mais um jitter aleatório."""
    backoff = ESPERA_BASE_SEGUNDOS * (2 ** (tentativa - 1))
    jitter = random.uniform(0, ESPERA_BASE_SEGUNDOS)
    return backoff + jitter

async def _chamar_modelo(
    modelo: str, prompt: str, instrucao_sistema: str | None, temperatura: float
):
    """Uma única chamada a um modelo, com tempo máximo de espera."""
    return await asyncio.wait_for(
        _cliente.aio.models.generate_content(
            model=modelo,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=temperatura,
                system_instruction=instrucao_sistema,
            ),
        ),
        timeout=TIMEOUT_SEGUNDOS,
    )

async def gerar_texto(
    prompt: str,
    instrucao_sistema: str | None = None,
    temperatura: float = TEMPERATURA_PADRAO,
) -> RespostaLLM:
    """A ÚNICA função do projeto que chama o LLM.

    Tenta o modelo principal e, se ele falhar, o reserva. Erros temporários
    são repetidos com backoff exponencial e jitter; erros permanentes param na hora.
    """
    modelos = [MODELO_PRINCIPAL] + ([MODELO_RESERVA] if MODELO_RESERVA else [])
    inicio = time.perf_counter()
    tentativas = 0
    ultimo_erro: Exception | None = None

    for modelo in modelos:
        for tentativa in range(1, MAX_TENTATIVAS + 1):
            tentativas += 1
            try:
                resposta = await _chamar_modelo(
                    modelo, prompt, instrucao_sistema, temperatura
                )
            except Exception as erro:
                ultimo_erro = erro

                if _modelo_inexistente(erro):
                    break  # não adianta repetir: vai direto para o próximo modelo

                if not _eh_temporario(erro):
                    # 400, 401, 403...: o pedido ou a chave estão errados
                    raise ErroLLM(f"Erro permanente no modelo {modelo}: {erro}") from erro

                if tentativa < MAX_TENTATIVAS:
                    await asyncio.sleep(_tempo_de_espera(tentativa))
                continue  # tenta de novo o mesmo modelo

            # Deu certo
            latencia_ms = int((time.perf_counter() - inicio) * 1000)
            uso = resposta.usage_metadata
            return RespostaLLM(
                texto=resposta.text or "",
                modelo=modelo,
                tokens_entrada=(uso.prompt_token_count or 0) if uso else 0,
                tokens_saida=(uso.candidates_token_count or 0) if uso else 0,
                latencia_ms=latencia_ms,
                tentativas=tentativas,
                usou_reserva=modelo != MODELO_PRINCIPAL,
            )

    raise ErroLLM(
        f"Nenhum modelo respondeu após {tentativas} tentativa(s). Último erro: {ultimo_erro}"
    ) from ultimo_erro