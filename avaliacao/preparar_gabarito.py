"""
Prepara o gabarito da Fase 1 (categorização com IA) a partir dos gastos reais.

Entrada:  avaliacao/dados/gastos_reais.csv   (exportado do Neon: descricao, categoria, vezes)
          avaliacao/dados/correcoes.csv      (opcional: suas revisões; separador ";")
                                              A categoria pode ter alternativas com "|", ex.: "Lazer|Presentes"
                                              = qualquer uma das duas conta como acerto.
Saídas:   avaliacao/dados/gabarito.csv       (descrições com categoria conhecida, para medir acerto)
          avaliacao/dados/sem_categoria.csv  (descrições "Não Sei"/"Não Categorizado": a IA pode sugerir,
                                              mas não dá para medir acerto sem a resposta certa)

Os arquivos em avaliacao/dados/ ficam fora do git (.gitignore): são dados reais.

Uso:  python avaliacao/preparar_gabarito.py
"""

import csv
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

PASTA = Path(__file__).parent / "dados"
ENTRADA = PASTA / "gastos_reais.csv"
CORRECOES = PASTA / "correcoes.csv"

# Categorias que significam "não sei a resposta": não servem de gabarito.
SEM_RESPOSTA = {"Não Sei", "Não Categorizado"}

# Ex.: "Havan Goiania - Parcela 3/4" -> "Havan Goiania"
_PARCELA = re.compile(r"\s*-\s*Parcela\s+\d+/\d+\s*$", re.IGNORECASE)
# Ex.: "Market4u*Compra*672113" -> "Market4u*Compra" (o número muda a cada compra)
_NUMERO_FINAL = re.compile(r"\*\d+$")


def normalizar_texto(texto: str) -> str:
    """Chave de comparação: sem acento, minúsculo, sem espaços/pontuação."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", sem_acento.lower())


def limpar_descricao(descricao: str) -> str:
    d = descricao.strip()
    d = _PARCELA.sub("", d)
    d = _NUMERO_FINAL.sub("", d)
    return d.strip()


def main() -> None:
    linhas = list(csv.DictReader(ENTRADA.open(encoding="utf-8")))

    # Mapa "nome normalizado" -> nome bonito da categoria (junta "Lazer " e "Lazer", etc.)
    nomes_categoria = {}
    for linha in linhas:
        cat = linha["categoria"].strip()
        nomes_categoria.setdefault(normalizar_texto(cat), cat)

    # Agrupa as linhas pela descrição limpa, somando as vezes de cada categoria.
    grupos = defaultdict(Counter)
    exemplo = {}
    for linha in linhas:
        desc = limpar_descricao(linha["descricao"])
        chave = normalizar_texto(desc)
        cat = nomes_categoria[normalizar_texto(linha["categoria"])]
        grupos[chave][cat] += int(linha["vezes"])
        exemplo.setdefault(chave, desc)

    # Revisões feitas à mão: valem mais que o histórico.
    correcoes = {}
    if CORRECOES.exists():
        for linha in csv.DictReader(CORRECOES.open(encoding="utf-8-sig"), delimiter=";"):
            correcoes[normalizar_texto(limpar_descricao(linha["descricao"]))] = linha["categoria"].strip()

    gabarito, sem_categoria, descartadas = [], [], []
    for chave, cats in grupos.items():
        desc = exemplo[chave]

        # Descrição que é o próprio nome da categoria ("Lazer", "Saúde"): teste trivial, descarta.
        if chave in nomes_categoria:
            descartadas.append(desc)
            continue

        com_resposta = Counter({c: n for c, n in cats.items() if c not in SEM_RESPOSTA})
        total = sum(cats.values())
        if not com_resposta:
            sem_categoria.append({"descricao": desc, "vezes": total})
            continue

        categoria, _ = com_resposta.most_common(1)[0]
        revisar = ""
        if chave in correcoes:
            categoria = correcoes.pop(chave)
            revisar = "revisado"
        elif len(cats) > 1:
            outras = ", ".join(f"{c} ({n}x)" for c, n in cats.most_common())
            revisar = f"categorias diferentes: {outras}"
        gabarito.append({"descricao": desc, "categoria": categoria, "vezes": total, "revisar": revisar})

    for chave in correcoes:
        print(f"AVISO: correção sem descrição correspondente: {chave}")

    gabarito.sort(key=lambda g: (g["categoria"], -g["vezes"]))
    sem_categoria.sort(key=lambda g: -g["vezes"])

    with (PASTA / "gabarito.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["descricao", "categoria", "vezes", "revisar"], delimiter=";")
        w.writeheader()
        w.writerows(gabarito)

    with (PASTA / "sem_categoria.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["descricao", "vezes"], delimiter=";")
        w.writeheader()
        w.writerows(sem_categoria)

    print(f"Linhas lidas: {len(linhas)}  |  descrições únicas após limpeza: {len(grupos)}")
    print(f"Gabarito: {len(gabarito)}  |  sem categoria: {len(sem_categoria)}  |  descartadas: {len(descartadas)}")
    print("Por categoria no gabarito:")
    for cat, n in Counter(g["categoria"] for g in gabarito).most_common():
        print(f"  {cat}: {n}")


if __name__ == "__main__":
    main()
