from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from llm import ErroLLM, gerar_texto
from schemas import PerguntaTeste, RespostaLLM
from seguranca import verificar_chave_interna

app = FastAPI()

@app.exception_handler(ErroLLM)
async def tratar_erro_llm(request: Request, erro: ErroLLM):
    """Quando nenhum modelo responde, devolve 503 com uma mensagem clara,
    em vez de um 500 genérico."""
    print(f"[ErroLLM] {erro}")  # aparece no terminal e nos logs do Render
    return JSONResponse(
        status_code=503,
        content={"detail": "O serviço de IA está indisponível no momento. Tente novamente."},
    )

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
