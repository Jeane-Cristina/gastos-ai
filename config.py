import os

from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
CHAVE_INTERNA = os.getenv("CHAVE_INTERNA")
MODELO_PRINCIPAL = os.getenv("MODELO_PRINCIPAL", "gemini-3.8-flash")
TEMPERATURA_PADRAO = float(os.getenv("TEMPERATURA_PADRAO", "0.2"))

if not CHAVE_INTERNA:
    raise RuntimeError(
        "CHAVE_INTERNA não configurada. Defina no .env (local) ou no painel do Render."
    )
if not GEMINI_API_KEY:
    raise RuntimeError(
        "GEMINI_API_KEY não configurada. Defina no .env (local) ou no painel do Render."
    )
