import secrets

from fastapi import Header, HTTPException, status

from config import CHAVE_INTERNA


def verificar_chave_interna(x_chave_interna: str | None = Header(default=None)):
    """Deixa passar só quem mandar o header X-Chave-Interna com a chave certa."""
    if x_chave_interna is None or not secrets.compare_digest(
        x_chave_interna.encode(), CHAVE_INTERNA.encode()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Chave interna inválida ou ausente.",
        )


def obter_usuario_id(x_usuario_id: str | None = Header(default=None)) -> str:
    """Lê o header X-Usuario-Id mandado pelo back .NET.

    Só o .NET conhece a chave interna, e ele tira esse id do JWT do usuário logado,
    nunca do que o usuário digita. Por isso o gastos-ai pode confiar nele.
    """
    if not x_usuario_id or not x_usuario_id.isdigit():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Header X-Usuario-Id ausente ou inválido.",
        )
    return x_usuario_id
