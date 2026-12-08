"""Configuração compartilhada dos testes.

As variáveis abaixo são definidas ANTES de importar o código do serviço, porque o
config.py lê o ambiente na hora em que é importado. Como o load_dotenv() não
sobrescreve variáveis que já existem, os testes NUNCA usam a chave real do Gemini
nem o banco real do .env.
"""

import os

os.environ["GEMINI_API_KEY"] = "chave-falsa-de-teste"
os.environ["CHAVE_INTERNA"] = "chave-interna-de-teste"
os.environ["MODELO_PRINCIPAL"] = "modelo-principal"
os.environ["MODELO_RESERVA"] = "modelo-reserva"
os.environ["MAX_TENTATIVAS"] = "3"
os.environ["TIMEOUT_SEGUNDOS"] = "0.5"
os.environ["ESPERA_BASE_SEGUNDOS"] = "0.001"  # esperas quase zero: testes rápidos
os.environ["LIMITE_RESPOSTAS_POR_DIA"] = "3"
os.environ["VERSAO_TERMO_IA"] = "termo-teste"
os.environ["RETENCAO_DIAS"] = "90"
# Banco só nos testes marcados com "banco", e sempre um banco de TESTE
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "")

import asyncio  # noqa: E402
from unittest.mock import MagicMock  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from google.genai import errors  # noqa: E402

import llm  # noqa: E402
import main  # noqa: E402

CHAVE = os.environ["CHAVE_INTERNA"]
VERSAO_TERMO = os.environ["VERSAO_TERMO_IA"]


def resposta_ok(texto="ok", entrada=10, saida=5):
    """Imita a resposta de sucesso do Gemini."""
    resposta = MagicMock()
    resposta.text = texto
    resposta.usage_metadata = MagicMock(prompt_token_count=entrada, candidates_token_count=saida)
    return resposta


def erro_api(codigo: int):
    """Imita um erro da API do Gemini (503, 404, 400...)."""
    classe = errors.ServerError if codigo >= 500 else errors.ClientError
    return classe(codigo, {"error": {"message": f"erro {codigo} simulado"}})


DEMORA = "demora"  # na sequência de respostas, simula um provedor que não responde a tempo


class ProvedorFalso:
    """Substitui o cliente do Gemini. Cada chamada consome o próximo item de `sequencia`:
    uma resposta (devolvida), uma exceção (lançada) ou DEMORA (estoura o timeout)."""

    def __init__(self):
        self.sequencia = []
        self.chamadas = []  # (modelo, prompt, instrucao_sistema) de cada chamada recebida
        self.configs = []  # config completa de cada chamada (temperatura, esquema JSON...)

    async def generate_content(self, model, contents, config):
        self.chamadas.append((model, contents, config.system_instruction))
        self.configs.append(config)
        item = self.sequencia.pop(0) if self.sequencia else resposta_ok()
        if item == DEMORA:
            await asyncio.sleep(5)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def provedor(monkeypatch):
    """Provedor falso no lugar do Gemini: nenhum teste chama a API de verdade."""
    falso = ProvedorFalso()
    cliente = MagicMock()
    cliente.aio.models.generate_content = falso.generate_content
    monkeypatch.setattr(llm, "_cliente", cliente)
    return falso


@pytest.fixture
def consentido(monkeypatch):
    """Para testes sem banco: o usuário aceitou o termo e ainda não usou o limite."""

    async def consentimento(usuario_id):
        return {"versao_termo": VERSAO_TERMO, "aceito_em": None}

    async def contar(usuario_id):
        return 0

    monkeypatch.setattr(llm, "obter_consentimento", consentimento)
    monkeypatch.setattr(llm, "contar_respostas_24h", contar)


@pytest.fixture
def cliente():
    """Cliente HTTP do FastAPI, com o ciclo de vida (liga e desliga o servidor)."""
    with TestClient(main.app) as c:
        yield c


def cabecalhos(usuario_id="7"):
    return {"X-Chave-Interna": CHAVE, "X-Usuario-Id": usuario_id}
