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
