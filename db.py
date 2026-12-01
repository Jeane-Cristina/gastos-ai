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

-- Quem aceitou o termo de uso da IA, e qual versão do termo
CREATE TABLE IF NOT EXISTS consentimentos_ia (
    usuario_id    TEXT        PRIMARY KEY,
    versao_termo  TEXT        NOT NULL,
    aceito_em     TIMESTAMPTZ NOT NULL DEFAULT now()
);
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


class BancoIndisponivel(Exception):
    """Não foi possível consultar o banco (não configurado ou fora do ar)."""


async def obter_consentimento(usuario_id: str) -> dict | None:
    """Versão e data do termo aceito pelo usuário, ou None se ele nunca aceitou.

    Diferente do registro de uso, aqui uma falha do banco NÃO é ignorada:
    sem saber se o usuário consentiu, a IA não pode ser usada.
    """
    if _pool is None:
        raise BancoIndisponivel("DATABASE_URL não configurada.")
    try:
        linha = await _pool.fetchrow(
            "SELECT versao_termo, aceito_em FROM consentimentos_ia WHERE usuario_id = $1",
            usuario_id,
        )
    except Exception as falha:
        raise BancoIndisponivel(str(falha)) from falha
    return dict(linha) if linha else None


async def registrar_consentimento(usuario_id: str, versao_termo: str) -> None:
    """Grava (ou atualiza) o aceite do termo."""
    if _pool is None:
        raise BancoIndisponivel("DATABASE_URL não configurada.")
    await _pool.execute(
        """
        INSERT INTO consentimentos_ia (usuario_id, versao_termo, aceito_em)
        VALUES ($1, $2, now())
        ON CONFLICT (usuario_id)
        DO UPDATE SET versao_termo = EXCLUDED.versao_termo, aceito_em = now()
        """,
        usuario_id,
        versao_termo,
    )


async def revogar_consentimento(usuario_id: str) -> None:
    """Remove o aceite: a partir daqui, a IA fica desligada para esse usuário."""
    if _pool is None:
        raise BancoIndisponivel("DATABASE_URL não configurada.")
    await _pool.execute("DELETE FROM consentimentos_ia WHERE usuario_id = $1", usuario_id)


async def apagar_registros_antigos(dias: int) -> int:
    """Apaga os registros de uso da IA mais antigos que `dias`. Devolve quantos apagou."""
    if _pool is None or dias <= 0:
        return 0
    resultado = await _pool.execute(
        "DELETE FROM chamadas_llm WHERE criado_em < now() - make_interval(days => $1)",
        dias,
    )
    # O asyncpg devolve um texto como "DELETE 42"
    return int(resultado.split()[-1])
