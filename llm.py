import time

from google import genai
from google.genai import types

from config import GEMINI_API_KEY, MODELO_PRINCIPAL, TEMPERATURA_PADRAO
from schemas import RespostaLLM

_cliente = genai.Client(api_key=GEMINI_API_KEY)


async def gerar_texto(
    prompt: str,
    instrucao_sistema: str | None = None,
    temperatura: float = TEMPERATURA_PADRAO,
) -> RespostaLLM:
    """A ÚNICA função do projeto que chama o LLM.

    Retry, fallback, registro de custo e limites vão entrar aqui nas próximas tarefas.
    """
    inicio = time.perf_counter()

    resposta = await _cliente.aio.models.generate_content(
        model=MODELO_PRINCIPAL,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=temperatura,
            system_instruction=instrucao_sistema,
        ),
    )

    latencia_ms = int((time.perf_counter() - inicio) * 1000)
    uso = resposta.usage_metadata

    return RespostaLLM(
        texto=resposta.text or "",
        modelo=MODELO_PRINCIPAL,
        tokens_entrada=(uso.prompt_token_count or 0) if uso else 0,
        tokens_saida=(uso.candidates_token_count or 0) if uso else 0,
        latencia_ms=latencia_ms,
    )
