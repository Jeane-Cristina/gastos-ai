from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

import db
from llm import ErroLLM, LimiteExcedido, gerar_texto
from schemas import PedidoGeracao, PerguntaTeste, RespostaLLM
from seguranca import obter_usuario_id, verificar_chave_interna


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    """O que roda quando o servidor liga (antes do yield) e quando desliga (depois)."""
    await db.iniciar()
    yield
    await db.encerrar()


app = FastAPI(lifespan=ciclo_de_vida)


@app.exception_handler(LimiteExcedido)
async def tratar_limite_excedido(request: Request, erro: LimiteExcedido):
    """Usuário passou do limite diário: 429 (Too Many Requests) com mensagem amigável."""
    print(f"[Limite] {erro}")
    return JSONResponse(
        status_code=429,
        content={
            "detail": "Você atingiu o limite diário de perguntas à IA. Ele é renovado em até 24 horas."
        },
    )


@app.exception_handler(ErroLLM)
async def tratar_erro_llm(request: Request, erro: ErroLLM):
    """Quando nenhum modelo responde, devolve 503 com uma mensagem clara,
    em vez de um 500 genérico."""
    print(f"[ErroLLM] {erro}")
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
async def teste_llm(
    pergunta: PerguntaTeste,
    usuario_id: str = Depends(obter_usuario_id),
):
    """Rota de teste: manda um texto ao LLM pela função única e devolve a resposta."""
    return await gerar_texto(
        pergunta.texto, funcionalidade="teste", usuario_id=usuario_id
    )


@app.post(
    "/gerar",
    response_model=RespostaLLM,
    dependencies=[Depends(verificar_chave_interna)],
)
async def gerar(
    pedido: PedidoGeracao,
    usuario_id: str = Depends(obter_usuario_id),
):
    """Rota geral: o back .NET manda o prompt pronto (com os dados do usuário)
    e a instrução de sistema; o gastos-ai cuida de mascarar, tentar de novo,
    usar o reserva e registrar o custo."""
    opcionais = {}
    if pedido.temperatura is not None:
        opcionais["temperatura"] = pedido.temperatura
    return await gerar_texto(
        pedido.prompt,
        funcionalidade=pedido.funcionalidade,
        instrucao_sistema=pedido.instrucao_sistema,
        usuario_id=usuario_id,
        **opcionais,
    )
