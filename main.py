import asyncio
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

import db
from categorizacao import categorizar
from config import RETENCAO_DIAS, VERSAO_TERMO_IA
from llm import ConsentimentoNecessario, ErroLLM, LimiteExcedido, gerar_texto
from privacidade import mascarar
from schemas import (
    EstadoConsentimento,
    PedidoCategorizacao,
    PedidoConsentimento,
    PedidoFeedbackCategorizacao,
    PedidoGeracao,
    RespostaCategorizacao,
    PerguntaTeste,
    RespostaLLM,
)
from seguranca import obter_usuario_id, verificar_chave_interna


async def limpar_registros_periodicamente():
    """Retenção (LGPD): apaga os registros de uso mais antigos que RETENCAO_DIAS,
    ao ligar o servidor e depois uma vez por dia."""
    while True:
        try:
            apagados = await db.apagar_registros_antigos(RETENCAO_DIAS)
            if apagados:
                print(f"[retenção] {apagados} registro(s) com mais de {RETENCAO_DIAS} dias apagado(s).")
        except Exception as falha:
            print(f"[retenção] Falha ao apagar registros antigos: {falha}")
        await asyncio.sleep(24 * 60 * 60)


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    """O que roda quando o servidor liga (antes do yield) e quando desliga (depois)."""
    await db.iniciar()
    limpeza = asyncio.create_task(limpar_registros_periodicamente())
    yield
    limpeza.cancel()
    await db.encerrar()


app = FastAPI(lifespan=ciclo_de_vida)


@app.exception_handler(ConsentimentoNecessario)
async def tratar_consentimento_necessario(request: Request, erro: ConsentimentoNecessario):
    """Usuário não aceitou o termo de uso da IA: 403 com um código que o front reconhece."""
    return JSONResponse(
        status_code=403,
        content={
            "detail": "Para usar os recursos de IA, aceite o termo de uso da IA.",
            "codigo": "consentimento_necessario",
        },
    )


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


@app.post(
    "/categorizar",
    response_model=RespostaCategorizacao,
    dependencies=[Depends(verificar_chave_interna)],
)
async def categorizar_gastos(
    pedido: PedidoCategorizacao,
    usuario_id: str = Depends(obter_usuario_id),
):
    """Fase 1: sugere categorias para um lote de descrições, escolhendo só entre
    as categorias do usuário. O back .NET chama esta rota apenas para as descrições
    que o histórico não conseguiu categorizar."""
    return await categorizar(
        pedido.descricoes,
        pedido.categorias,
        exemplos=pedido.exemplos,
        usuario_id=usuario_id,
        explicacoes=pedido.descricoes_categorias,
    )


@app.post(
    "/categorizar/feedback",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verificar_chave_interna)],
)
async def feedback_categorizacao(
    pedido: PedidoFeedbackCategorizacao,
    usuario_id: str = Depends(obter_usuario_id),
):
    """Guarda o que foi sugerido x o que o usuário escolheu ao importar.

    Só grava para quem aceitou o termo da IA (o feedback é dado de uso da IA) e
    mascara a descrição, como em tudo que vai para o provedor. É melhor esforço:
    sem banco ou sem consentimento, responde 204 do mesmo jeito e não grava nada.
    """
    try:
        consentimento = await db.obter_consentimento(usuario_id)
    except db.BancoIndisponivel:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    if not consentimento or consentimento["versao_termo"] != VERSAO_TERMO_IA:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    itens = [
        {
            "descricao": mascarar(item.descricao)[0],
            "sugerida": item.sugerida,
            "escolhida": item.escolhida,
            "confianca": item.confianca,
            "origem": item.origem,
            "aceitou": item.sugerida is not None
            and item.sugerida.strip().lower() == item.escolhida.strip().lower(),
        }
        for item in pedido.itens
    ]
    await db.registrar_feedback_categorizacao(usuario_id, itens)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get(
    "/consentimento",
    response_model=EstadoConsentimento,
    dependencies=[Depends(verificar_chave_interna)],
)
async def ver_consentimento(usuario_id: str = Depends(obter_usuario_id)):
    """Se o usuário já aceitou a versão atual do termo de uso da IA."""
    try:
        atual = await db.obter_consentimento(usuario_id)
    except db.BancoIndisponivel as falha:
        raise ErroLLM(f"Não foi possível verificar o consentimento: {falha}") from falha
    return EstadoConsentimento(
        aceito=bool(atual) and atual["versao_termo"] == VERSAO_TERMO_IA,
        versao_atual=VERSAO_TERMO_IA,
        versao_aceita=atual["versao_termo"] if atual else None,
        aceito_em=atual["aceito_em"] if atual else None,
    )


@app.post(
    "/consentimento",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verificar_chave_interna)],
)
async def aceitar_consentimento(
    pedido: PedidoConsentimento,
    usuario_id: str = Depends(obter_usuario_id),
):
    """Registra o aceite. Só vale para a versão atual: garante que o usuário viu o texto vigente."""
    if pedido.versao != VERSAO_TERMO_IA:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"O termo foi atualizado. Versão atual: {VERSAO_TERMO_IA}.",
        )
    try:
        await db.registrar_consentimento(usuario_id, VERSAO_TERMO_IA)
    except db.BancoIndisponivel as falha:
        raise ErroLLM(f"Não foi possível registrar o consentimento: {falha}") from falha
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.delete(
    "/consentimento",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verificar_chave_interna)],
)
async def revogar_consentimento(usuario_id: str = Depends(obter_usuario_id)):
    """Desliga a IA para o usuário. Ele pode aceitar de novo quando quiser."""
    try:
        await db.revogar_consentimento(usuario_id)
    except db.BancoIndisponivel as falha:
        raise ErroLLM(f"Não foi possível revogar o consentimento: {falha}") from falha
    return Response(status_code=status.HTTP_204_NO_CONTENT)
