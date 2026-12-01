"""Conexão com o PostgreSQL e registro das chamadas ao LLM."""

import asyncpg

from config import DATABASE_URL

_pool: asyncpg.Pool | None = None

CRIAR_TABELA = """
CREATE TABLE IF NOT EXISTS chamadas_llm (
    id              BIGSERIAL PRIMARY KEY,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now(),
    funcionalidade  TEXT        NOT NULL,
    modelo          TEXT        NOT NULL,
    tentativa       INT         NOT NULL,
    tokens_entrada  INT         NOT NULL DEFAULT 0,
    tokens_saida    INT         NOT NULL DEFAULT 0,
    custo_usd       NUMERIC(14, 8),
    latencia_ms     INT         NOT NULL,
    sucesso         BOOLEAN     NOT NULL,
    erro            TEXT
);
CREATE INDEX IF NOT EXISTS ix_chamadas_llm_criado_em ON chamadas_llm (criado_em);

ALTER TABLE chamadas_llm ADD COLUMN IF NOT EXISTS usuario_id TEXT;
CREATE INDEX IF NOT EXISTS ix_chamadas_llm_usuario ON chamadas_llm (usuario_id, criado_em);
"""

INSERIR = """
INSERT INTO chamadas_llm
    (funcionalidade, modelo, tentativa, tokens_entrada, tokens_saida,
     custo_usd, latencia_ms, sucesso, erro, usuario_id)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
"""


async def iniciar() -> None:
    """Abre as conexões e garante que a tabela existe. Roda quando o servidor liga."""
    global _pool
    if not DATABASE_URL:
        print("[db] DATABASE_URL não configurada: as chamadas NÃO serão registradas.")
        return
    _pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=5)
    async with _pool.acquire() as conexao:
        await conexao.execute(CRIAR_TABELA)


async def encerrar() -> None:
    """Fecha as conexões. Roda quando o servidor desliga."""
    if _pool is not None:
        await _pool.close()


async def registrar_chamada(
    *,
    funcionalidade: str,
    modelo: str,
    tentativa: int,
    tokens_entrada: int,
    tokens_saida: int,
    custo_usd: float | None,
    latencia_ms: int,
    sucesso: bool,
    erro: str | None = None,
    usuario_id: str | None = None,
) -> None:
    """Grava uma linha na tabela. Se o banco falhar, avisa no log e segue:
    um problema no registro nunca pode derrubar a resposta ao usuário."""
    if _pool is None:
        return
    try:
        await _pool.execute(
            INSERIR,
            funcionalidade,
            modelo,
            tentativa,
            tokens_entrada,
            tokens_saida,
            custo_usd,
            latencia_ms,
            sucesso,
            erro,
            usuario_id,
        )
    except Exception as falha:
        print(f"[db] Falha ao registrar chamada: {falha}")


CONTAR_RESPOSTAS_24H = """
SELECT count(*)
FROM chamadas_llm
WHERE usuario_id = $1
  AND sucesso
  AND criado_em > now() - interval '24 hours'
"""


async def contar_respostas_24h(usuario_id: str) -> int | None:
    """Quantas respostas com sucesso o usuário recebeu nas últimas 24 horas.

    Devolve None se não for possível contar (banco não configurado ou fora do ar).
    Só as respostas com sucesso contam: tentativas que falharam não são culpa do usuário.
    """
    if _pool is None:
        return None
    try:
        return await _pool.fetchval(CONTAR_RESPOSTAS_24H, usuario_id)
    except Exception as falha:
        print(f"[db] Falha ao contar respostas do usuário: {falha}")
        return None
