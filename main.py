from fastapi import Depends, FastAPI

from llm import gerar_texto
from schemas import PerguntaTeste, RespostaLLM
from seguranca import verificar_chave_interna

app = FastAPI()


@app.get("/health")
async def health():
    """Rota aberta: o Render usa para saber se o serviço está vivo."""
    return {"status": "ok"}


@app.get("/", dependencies=[Depends(verificar_chave_interna)])
async def root():
    """Rota protegida: só responde com a chave interna."""
    return {"message": "Hello World"}


@app.post(
    "/teste-llm",
    response_model=RespostaLLM,
    dependencies=[Depends(verificar_chave_interna)],
)
async def teste_llm(pergunta: PerguntaTeste):
    """Rota de teste: manda um texto ao LLM pela função única e devolve a resposta."""
    return await gerar_texto(pergunta.texto)
