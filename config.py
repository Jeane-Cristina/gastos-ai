import os

from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
CHAVE_INTERNA = os.getenv("CHAVE_INTERNA")
DATABASE_URL = os.getenv("DATABASE_URL")
MODELO_PRINCIPAL = os.getenv("MODELO_PRINCIPAL", "gemini-3.6-flash")
MODELO_RESERVA = os.getenv("MODELO_RESERVA", "gemini-3.5-flash-lite")
TEMPERATURA_PADRAO = float(os.getenv("TEMPERATURA_PADRAO", "0.2"))
MAX_TENTATIVAS = int(os.getenv("MAX_TENTATIVAS", "3"))  # por modelo
TIMEOUT_SEGUNDOS = float(os.getenv("TIMEOUT_SEGUNDOS", "30"))  # por chamada
# A categorização manda um LOTE e recebe um JSON maior: precisa de mais tempo que o chat.
TIMEOUT_CATEGORIZACAO_SEGUNDOS = float(os.getenv("TIMEOUT_CATEGORIZACAO_SEGUNDOS", "45"))

# Quantas respostas da IA cada usuário pode receber em 24 horas (0 = sem limite).
# Protege a cota gratuita do Gemini, que é uma só para todos os usuários do app.
LIMITE_RESPOSTAS_POR_DIA = int(os.getenv("LIMITE_RESPOSTAS_POR_DIA", "50"))

# Privacidade (LGPD)
# Versão do termo de uso da IA. Mudou o texto do termo? Mude a versão:
# quem aceitou a versão antiga precisa aceitar de novo.
VERSAO_TERMO_IA = os.getenv("VERSAO_TERMO_IA", "2026-12-01")
# Por quantos dias os registros de uso da IA (tabela chamadas_llm) são guardados.
RETENCAO_DIAS = int(os.getenv("RETENCAO_DIAS", "90"))
ESPERA_BASE_SEGUNDOS = float(os.getenv("ESPERA_BASE_SEGUNDOS", "1"))

if not CHAVE_INTERNA:
    raise RuntimeError(
        "CHAVE_INTERNA não configurada. Defina no .env (local) ou no painel do Render."
    )
if not GEMINI_API_KEY:
    raise RuntimeError(
        "GEMINI_API_KEY não configurada. Defina no .env (local) ou no painel do Render."
    )
if MODELO_RESERVA == MODELO_PRINCIPAL:
    raise RuntimeError(
        "MODELO_RESERVA igual ao MODELO_PRINCIPAL: o reserva precisa ser outro modelo."
    )
if MAX_TENTATIVAS < 1:
    raise RuntimeError("MAX_TENTATIVAS precisa ser pelo menos 1.")