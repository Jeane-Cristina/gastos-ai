"""
Avaliação da Fase 1: quanto cada método acerta a categoria dos SEUS gastos reais.

Métodos comparados:
  chute_mais_comum      -> responde sempre a categoria mais usada. É a linha de base:
                           um método que não ganha dele não serve para nada.
  historico             -> igual ao CategorySuggestionService do back .NET hoje
                           (uma descrição "contém" a outra, sem normalizar nada)
  historico_normalizado -> o mesmo, mas comparando sem acento, sem "Parcela x/y",
                           sem códigos como "Ifd*" e ignorando "Não Sei"/"Não Categorizado"
  ia_sem_exemplos       -> só o LLM, recebendo a lista de categorias (zero-shot)
  ia_com_exemplos       -> o LLM com exemplos do seu histórico (few-shot)
  ia_com_explicacoes    -> o LLM com exemplos + a frase de cada categoria
                           (avaliacao/dados/explicacoes_categorias.csv, se existir)
  combinado             -> historico_normalizado primeiro; a melhor variante de IA só no que ele não achou

Para ser justo, cada gasto do gabarito é ESCONDIDO do histórico na hora de testar
(como se fosse a primeira compra naquela loja). Senão o histórico acertaria 100%.

Entradas: avaliacao/dados/gabarito.csv e gastos_reais.csv (rode antes o preparar_gabarito.py)
Saídas:   avaliacao/dados/resultados/<data-hora>.csv  (item a item)
          avaliacao/dados/resultados/<data-hora>.md   (resumo)

Uso (na raiz do projeto, com a venv ativa):
  python avaliacao/avaliar.py            # tudo (chama o Gemini: ~26 chamadas, lotes de 10)
  python avaliacao/avaliar.py --sem-ia   # só os métodos de histórico (não gasta cota)
"""

import argparse
import asyncio
import csv
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from preparar_gabarito import SEM_RESPOSTA, limpar_descricao, normalizar_texto

PASTA = Path(__file__).parent / "dados"
RAIZ = Path(__file__).parent.parent

# Prefixos de maquininha/app que só atrapalham a comparação ("Ifd*" = iFood, "Mp *" = Mercado Pago...)
PREFIXOS = ("ifd", "mp", "weq", "ipagpa", "valori", "valoriltda", "jimcom", "hna", "dl",
            "zp", "cappta", "infpay", "shopee", "spiti", "market4u", "bpg")


# ---------------------------------------------------------------- dados

def carregar():
    gabarito = []
    for linha in csv.DictReader((PASTA / "gabarito.csv").open(encoding="utf-8-sig"), delimiter=";"):
        gabarito.append({
            "descricao": linha["descricao"],
            "chave": normalizar_texto(linha["descricao"]),
            "aceitas": set(linha["categoria"].split("|")),
        })

    historico = []
    for linha in csv.DictReader((PASTA / "gastos_reais.csv").open(encoding="utf-8")):
        desc = linha["descricao"].strip()
        historico.append({
            "descricao": desc,
            "chave": normalizar_texto(limpar_descricao(desc)),
            "categoria": linha["categoria"].strip(),
            "vezes": int(linha["vezes"]),
        })
    return gabarito, historico


def categorias_do_usuario(historico):
    """As categorias reais (sem 'Não Sei'), juntando grafias diferentes, como o app mostraria."""
    nomes = {}
    for h in historico:
        if h["categoria"] not in SEM_RESPOSTA:
            nomes.setdefault(normalizar_texto(h["categoria"]), h["categoria"])
    return sorted(nomes.values())


# ---------------------------------------------------------------- histórico

def historico_atual(descricao, historico):
    """Cópia fiel do CategorySuggestionService.SuggestAsync do back .NET."""
    votos = Counter()
    d = descricao.lower()
    for h in historico:
        hd = h["descricao"].lower()
        if hd and (hd in d or d in hd):
            votos[h["categoria"]] += h["vezes"]
    return votos.most_common(1)[0][0] if votos else None


def chave_comparacao(descricao):
    chave = normalizar_texto(limpar_descricao(descricao))
    for prefixo in sorted(PREFIXOS, key=len, reverse=True):
        if chave.startswith(prefixo) and len(chave) > len(prefixo) + 3:
            return chave[len(prefixo):]
    return chave


def historico_normalizado(descricao, historico):
    votos = Counter()
    d = chave_comparacao(descricao)
    for h in historico:
        if h["categoria"] in SEM_RESPOSTA:
            continue
        hd = chave_comparacao(h["descricao"])
        if len(hd) >= 4 and len(d) >= 4 and (hd in d or d in hd):
            votos[normalizar_texto(h["categoria"])] += h["vezes"]
    if not votos:
        return None
    vencedora = votos.most_common(1)[0][0]
    return next(h["categoria"] for h in historico if normalizar_texto(h["categoria"]) == vencedora)


def sem_o_item(historico, chave):
    """Leave-one-out: o histórico sem nenhuma ocorrência deste gasto."""
    return [h for h in historico if h["chave"] != chave]


def exemplos_few_shot(historico, categorias, por_categoria=2):
    """Os gastos mais frequentes de cada categoria viram exemplos no prompt."""
    from schemas import ExemploCategoria

    agrupado = defaultdict(Counter)
    for h in historico:
        if h["categoria"] in SEM_RESPOSTA or h["chave"] == normalizar_texto(h["categoria"]):
            continue
        agrupado[normalizar_texto(h["categoria"])][limpar_descricao(h["descricao"])] += h["vezes"]
    nome = {normalizar_texto(c): c for c in categorias}
    exemplos = []
    for chave_cat, descs in agrupado.items():
        for desc, _ in descs.most_common(por_categoria):
            exemplos.append(ExemploCategoria(descricao=desc, categoria=nome.get(chave_cat, chave_cat)))
    return exemplos


# ---------------------------------------------------------------- IA

def carregar_explicacoes():
    """Frases das categorias: avaliacao/dados/explicacoes_categorias.csv (categoria;explicacao)."""
    arquivo = PASTA / "explicacoes_categorias.csv"
    if not arquivo.exists():
        return {}
    return {
        linha["categoria"].strip(): linha["explicacao"].strip()
        for linha in csv.DictReader(arquivo.open(encoding="utf-8-sig"), delimiter=";")
        if linha["explicacao"].strip()
    }


async def rodar_ia(gabarito, historico, categorias, com_exemplos, lote, pausa, explicacoes=None):
    sys.path.insert(0, str(RAIZ))
    from categorizacao import categorizar
    from llm import ErroLLM

    resultado, tokens, chamadas = {}, [0, 0], 0
    for inicio in range(0, len(gabarito), lote):
        bloco = gabarito[inicio:inicio + lote]
        exemplos = None
        if com_exemplos:
            # Exemplos só de gastos que NÃO estão neste lote (senão seria cola).
            chaves = {g["chave"] for g in bloco}
            exemplos = exemplos_few_shot([h for h in historico if h["chave"] not in chaves], categorias)
        if chamadas:
            await asyncio.sleep(pausa)  # respeita o limite por minuto do plano gratuito
        chamadas += 1
        try:
            resposta = await categorizar(
                [g["descricao"] for g in bloco], categorias, exemplos, explicacoes=explicacoes
            )
        except ErroLLM as falha:
            # Um lote que falhou não derruba a avaliação inteira: os gastos dele
            # ficam "sem resposta" (contam como erro no acerto geral) e seguimos.
            print(f"  lote {chamadas}: FALHOU ({falha}). {len(bloco)} gastos ficam sem resposta.", flush=True)
            for g in bloco:
                resultado[g["chave"]] = (None, 0.0)
            continue
        tokens[0] += resposta.tokens_entrada
        tokens[1] += resposta.tokens_saida
        for g, item in zip(bloco, resposta.itens):
            resultado[g["chave"]] = (item.categoria, item.confianca)
        print(
            f"  lote {chamadas}: {len(bloco)} gastos, modelo {resposta.modelo}, "
            f"{resposta.tentativas} tentativa(s), {resposta.latencia_ms / 1000:.1f} s",
            flush=True,
        )
    return resultado, tokens, chamadas


# ---------------------------------------------------------------- métricas

def resumir(nome, previstas, gabarito):
    respondidos = acertos = 0
    por_categoria = defaultdict(lambda: [0, 0])  # categoria -> [acertos, total]
    for g in gabarito:
        prevista = previstas.get(g["chave"])
        certo = prevista in g["aceitas"]
        cat = "|".join(sorted(g["aceitas"]))
        por_categoria[cat][1] += 1
        if prevista:
            respondidos += 1
            acertos += certo
            por_categoria[cat][0] += certo
    total = len(gabarito)
    return {
        "metodo": nome,
        "cobertura": respondidos / total,
        "precisao": acertos / respondidos if respondidos else 0.0,
        "acerto_geral": acertos / total,
        "por_categoria": por_categoria,
    }


def precisao_recall_por_categoria(previstas, gabarito):
    """Para cada categoria:
    - precisão: das vezes que o método DISSE essa categoria, quantas estavam certas;
    - recall:   dos gastos que ERAM dessa categoria, quantos o método acertou.
    O Big Lar (Lazer|Presentes) conta para as duas categorias aceitas."""
    disse, disse_certo, era, era_acertou = Counter(), Counter(), Counter(), Counter()
    for g in gabarito:
        prevista = previstas.get(g["chave"])
        certo = prevista in g["aceitas"]
        for cat in g["aceitas"]:
            era[cat] += 1
            era_acertou[cat] += certo
        if prevista:
            disse[prevista] += 1
            disse_certo[prevista] += certo
    linhas = []
    for cat in sorted(set(era) | set(disse)):
        precisao = disse_certo[cat] / disse[cat] if disse[cat] else None
        recall = era_acertou[cat] / era[cat] if era[cat] else None
        linhas.append((cat, era[cat], disse[cat], precisao, recall))
    return linhas


def faixas_de_confianca(ia, gabarito):
    """A confiança que o modelo declara ajuda a separar acerto de erro?"""
    linhas = []
    for minimo in (0.5, 0.7, 0.8, 0.9):
        dentro = [g for g in gabarito if ia[g["chave"]][0] and ia[g["chave"]][1] >= minimo]
        acertos = sum(ia[g["chave"]][0] in g["aceitas"] for g in dentro)
        linhas.append((minimo, len(dentro), acertos))
    return linhas


def pct(x):
    return f"{x * 100:.0f}%"


# ---------------------------------------------------------------- principal

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sem-ia", action="store_true", help="só os métodos de histórico")
    parser.add_argument("--lote", type=int, default=10, help="gastos por chamada ao LLM")
    parser.add_argument("--pausa", type=float, default=6, help="segundos entre chamadas")
    args = parser.parse_args()

    gabarito, historico = carregar()
    categorias = categorias_do_usuario(historico)
    print(f"Gabarito: {len(gabarito)} gastos | categorias do usuário: {len(categorias)}")

    contagem = Counter()
    for h in historico:
        if h["categoria"] not in SEM_RESPOSTA:
            contagem[h["categoria"]] += h["vezes"]
    mais_comum = contagem.most_common(1)[0][0]

    previsoes = {
        "chute_mais_comum": {g["chave"]: mais_comum for g in gabarito},
        "historico": {g["chave"]: historico_atual(g["descricao"], sem_o_item(historico, g["chave"])) for g in gabarito},
        "historico_normalizado": {g["chave"]: historico_normalizado(g["descricao"], sem_o_item(historico, g["chave"])) for g in gabarito},
    }
    confiancas, custo = {}, {}

    if not args.sem_ia:
        explicacoes = carregar_explicacoes()
        variantes = [("ia_sem_exemplos", False, None), ("ia_com_exemplos", True, None)]
        if explicacoes:
            print(f"Explicações de categoria: {', '.join(explicacoes)}")
            variantes.append(("ia_com_explicacoes", True, explicacoes))
        for nome, com_exemplos, expl in variantes:
            print(f"Rodando {nome}...")
            ia, tokens, chamadas = asyncio.run(
                rodar_ia(gabarito, historico, categorias, com_exemplos, args.lote, args.pausa, expl)
            )
            previsoes[nome] = {k: v[0] for k, v in ia.items()}
            confiancas[nome] = ia
            custo[nome] = (chamadas, *tokens)
        melhor_ia = variantes[-1][0]  # a variante mais completa
        previsoes["combinado"] = {
            k: previsoes["historico_normalizado"][k] or previsoes[melhor_ia][k]
            for k in previsoes["historico_normalizado"]
        }

    resumos = [resumir(nome, p, gabarito) for nome, p in previsoes.items()]

    # ---------- relatório
    md = [f"# Avaliação da categorização — {datetime.now():%d/%m/%Y %H:%M}", "",
          f"{len(gabarito)} gastos reais, {len(categorias)} categorias, cada gasto escondido do histórico no teste.", "",
          "| Método | Cobertura | Precisão | Acerto geral |", "|---|---|---|---|"]
    for r in resumos:
        md.append(f"| {r['metodo']} | {pct(r['cobertura'])} | {pct(r['precisao'])} | {pct(r['acerto_geral'])} |")
    md += ["", "- **Cobertura**: em quantos gastos o método deu alguma resposta.",
           "- **Precisão**: dos que respondeu, quantos acertou.",
           "- **Acerto geral**: acertos sobre o total (não responder conta como erro)."]

    for nome, (chamadas, ent, sai) in custo.items():
        md.append(f"- {nome}: {chamadas} chamadas, {ent} tokens de entrada, {sai} de saída.")

    for nome, ia in confiancas.items():
        md += ["", f"## Confiança declarada pela IA ({nome})", "",
               "| Confiança mínima | Gastos | Precisão |", "|---|---|---|"]
        for minimo, n, acertos in faixas_de_confianca(ia, gabarito):
            md.append(f"| {minimo} | {n} | {pct(acertos / n) if n else '-'} |")

    for nome in [n for n in previsoes if n.startswith("ia_")][-1:] + ["combinado"]:
        if nome not in previsoes:
            continue
        md += ["", f"## Precisão e recall por categoria ({nome})", "",
               "- **Precisão**: das vezes que disse a categoria, quantas acertou (erra pouco quando fala?).",
               "- **Recall**: dos gastos que eram da categoria, quantos encontrou (deixa passar?).", "",
               "| Categoria | Eram | Disse | Precisão | Recall |", "|---|---|---|---|---|"]
        for cat, eram, disse, precisao, recall in precisao_recall_por_categoria(previsoes[nome], gabarito):
            md.append(
                f"| {cat} | {eram} | {disse} | {pct(precisao) if precisao is not None else '-'} "
                f"| {pct(recall) if recall is not None else '-'} |"
            )

    md += ["", "## Acerto geral por categoria (= recall)", "",
           "| Categoria | Gastos | " + " | ".join(r["metodo"] for r in resumos) + " |",
           "|---|---|" + "---|" * len(resumos)]
    for cat in sorted(resumos[0]["por_categoria"]):
        total = resumos[0]["por_categoria"][cat][1]
        valores = [pct(r["por_categoria"][cat][0] / total) for r in resumos]
        md.append(f"| {cat} | {total} | " + " | ".join(valores) + " |")

    pasta_saida = PASTA / "resultados"
    pasta_saida.mkdir(exist_ok=True)
    carimbo = f"{datetime.now():%Y-%m-%d_%H-%M}"
    (pasta_saida / f"{carimbo}.md").write_text("\n".join(md), encoding="utf-8")

    with (pasta_saida / f"{carimbo}.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["descricao", "gabarito", *previsoes, *[f"confianca_{n}" for n in confiancas]])
        for g in gabarito:
            w.writerow([
                g["descricao"], "|".join(sorted(g["aceitas"])),
                *[previsoes[n][g["chave"]] or "" for n in previsoes],
                *[f"{confiancas[n][g['chave']][1]:.2f}" for n in confiancas],
            ])

    print("\n".join(md[:len(resumos) + 6]))
    print(f"\nRelatório completo: avaliacao/dados/resultados/{carimbo}.md")


if __name__ == "__main__":
    main()
