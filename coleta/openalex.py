"""Baixa do OpenAlex os trabalhos de física com pelo menos uma instituição brasileira.

Universo (união de duas consultas por ano):
  A. área "Physics and Astronomy" (field 31) em qualquer um dos tópicos do trabalho;
  B. fora da área 31, mas com "fisica" ou "physics" no texto de alguma afiliação
     (busca textual: custa 10x; o filtro fino autor a autor é feito depois);
  C. fora da área 31, publicados em periódicos de física matemática
     (coleta/periodicos_fisica_matematica.json): o OpenAlex classifica muita física
     matemática como "Mathematics".

Cada registro é compactado na hora (só o necessário para links e perfil).
Saída: dados/brutos/<ano>.jsonl.gz  (um trabalho por linha, sem duplicatas no ano)

Chave: variável de ambiente OPENALEX_API_KEY (nunca no código).
Uso:  python coleta/openalex.py                 todos os anos (retoma: pula anos já feitos)
      python coleta/openalex.py --recentes 90     publicados nos últimos 90 dias, mesclados nos anos
      python coleta/openalex.py --anos 2025 2026  rebaixa esses anos inteiros (pega indexação atrasada)
Filtros por data de criação/atualização são pagos no OpenAlex; por isso o incremental usa a
data de publicação.
"""
import os, re, sys, json, gzip, time, argparse, threading, pathlib, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import requests

API = "https://api.openalex.org/works"
KEY = os.environ["OPENALEX_API_KEY"]
RAIZ = pathlib.Path(__file__).resolve().parents[1]
BRUTOS = RAIZ / "dados" / "brutos"; BRUTOS.mkdir(parents=True, exist_ok=True)
BR = "authorships.institutions.country_code:BR"
SEL = ("id,doi,title,publication_year,publication_date,type,language,primary_location,"
       "best_oa_location,open_access,authorships,cited_by_count,primary_topic,topics,ids,is_retracted")
FISICA = re.compile(r"\bf[ií]sica\b|\bphysics\b|\bf[ií]sicas\b|\bphysique\b", re.I)
NAO_FISICA = re.compile(r"educa[cç][aã]o f[ií]sica|physical education|fisioterap|f[ií]sico-?qu[ií]mic|"
                        r"physical therapy|qu[ií]mica e f[ií]sica dos materiais", re.I)
PERIODICOS = json.loads((pathlib.Path(__file__).parent / "periodicos_fisica_matematica.json").read_text())
FISMAT = "primary_location.source.id:" + "|".join(PERIODICOS.values())
gasto = {"usd": 0.0}; trava = threading.Lock()


def get(params):
    ultimo = None
    for tent in range(12):
        try:
            r = requests.get(API, params={**params, "api_key": KEY}, timeout=180)
        except requests.RequestException as e:
            ultimo = type(e).__name__; time.sleep(min(60, 4 * 2 ** min(tent, 4))); continue
        if r.status_code == 429 or r.status_code >= 500:
            ultimo = r.status_code; time.sleep(min(60, 4 * 2 ** min(tent, 4))); continue
        r.raise_for_status()
        with trava:
            gasto["usd"] += float(r.headers.get("X-RateLimit-Cost-USD") or 0)
            if float(r.headers.get("X-RateLimit-Remaining-USD") or 1) < 0.02:
                raise SystemExit("orçamento diário do OpenAlex quase no fim; rode de novo amanhã")
        return r.json()
    raise RuntimeError(f"falhou ({ultimo}): {params.get('filter')}")


def compactar(w):
    au, br, paises, depto_fis = w.get("authorships") or [], [], set(), False
    for a in au:
        insts = a.get("institutions") or []
        paises |= {i.get("country_code") for i in insts if i.get("country_code")}
        ibr = [i for i in insts if i.get("country_code") == "BR"]
        if ibr:
            raws = a.get("raw_affiliation_strings") or []
            fis = any(FISICA.search(s) and not NAO_FISICA.search(s) for s in raws)
            depto_fis |= fis
            br.append({"nome": (a.get("author") or {}).get("display_name"),
                       "orcid": ((a.get("author") or {}).get("orcid") or "").replace("https://orcid.org/", "") or None,
                       "autor_id": ((a.get("author") or {}).get("id") or "").rsplit("/", 1)[-1] or None,
                       "inst": [i.get("display_name") for i in ibr], "inst_id": [i["id"].rsplit("/", 1)[-1] for i in ibr],
                       "fisica": fis})
    pl, oa = w.get("primary_location") or {}, w.get("open_access") or {}
    pt = w.get("primary_topic") or {}
    campos = {(t.get("field") or {}).get("id", "").rsplit("/", 1)[-1] for t in w.get("topics") or []}
    return {
        "id": w["id"].rsplit("/", 1)[-1], "doi": (w.get("doi") or "").replace("https://doi.org/", "") or None,
        "arxiv": ((w.get("ids") or {}).get("arxiv") or "").replace("https://arxiv.org/abs/", "") or None,
        "titulo": w.get("title"), "ano": w.get("publication_year"), "data": w.get("publication_date"),
        "tipo": w.get("type"), "idioma": w.get("language"), "retratado": w.get("is_retracted"),
        "veiculo": ((pl.get("source") or {}).get("display_name")), "veiculo_tipo": ((pl.get("source") or {}).get("type")),
        "link": pl.get("landing_page_url"), "oa": oa.get("is_oa"), "oa_status": oa.get("oa_status"),
        "oa_url": oa.get("oa_url"), "citacoes": w.get("cited_by_count"),
        "topico": pt.get("display_name"), "subarea": (pt.get("subfield") or {}).get("display_name"),
        "area": (pt.get("field") or {}).get("display_name"),
        "area31_principal": (pt.get("field") or {}).get("id", "").endswith("/31"),
        "area31_algum": "31" in campos, "depto_fisica_br": depto_fis,
        "periodico_fismat": ((pl.get("source") or {}).get("id") or "").rsplit("/", 1)[-1] in PERIODICOS.values(),
        "n_autores": len(au), "autores_truncados": len(au) >= 100,
        "primeiros_autores": [(a.get("author") or {}).get("display_name") for a in au[:3]],
        "autores_br": br[:30], "n_autores_br": len(br), "paises": sorted(paises),
    }


def baixar(filtro):
    cursor, n = "*", 0
    while cursor:
        js = get({"filter": filtro, "per_page": 200, "select": SEL, "cursor": cursor})
        for w in js["results"]:
            n += 1
            yield compactar(w)
        cursor = js["meta"].get("next_cursor")
        if not js["results"]:
            break


def coletar(filtro_extra):
    vistos = {}
    for w in baixar(f"{BR},topics.field.id:31,{filtro_extra}"):
        vistos[w["id"]] = w
    for w in baixar(f"{BR},topics.field.id:!31,raw_affiliation_strings.search:(fisica OR physics),{filtro_extra}"):
        vistos.setdefault(w["id"], w)
    for w in baixar(f"{BR},topics.field.id:!31,{FISMAT},{filtro_extra}"):
        vistos.setdefault(w["id"], w)
    return vistos


def gravar(destino, registros):
    tmp = destino.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        for w in registros:
            fh.write(json.dumps(w, ensure_ascii=False) + "\n")
    tmp.rename(destino)


def mesclar_recentes(dias):
    desde = (dt.date.today() - dt.timedelta(days=dias)).isoformat()
    mesclar(coletar(f"from_publication_date:{desde}"))


def mesclar(novos):
    por_ano = {}
    for w in novos.values():
        por_ano.setdefault(str(w["ano"]) if (w["ano"] or 0) >= 1990 else "antes-1990", []).append(w)
    for rot, ws in por_ano.items():
        f = BRUTOS / f"{rot}.jsonl.gz"
        atuais = {json.loads(l)["id"]: json.loads(l) for l in gzip.open(f, "rt", encoding="utf-8")} if f.exists() else {}
        antes = len(atuais)
        atuais.update({w["id"]: w for w in ws})
        gravar(f, atuais.values())
        print(f"{rot}: {len(ws)} recebidos, {len(atuais) - antes} novos (gasto US$ {gasto['usd']:.3f})", flush=True)


def fazer(rotulo, filtro_ano, refazer=False):
    destino = BRUTOS / f"{rotulo}.jsonl.gz"
    if destino.exists() and not refazer:
        return rotulo, "já feito"
    t0 = time.time()
    vistos = coletar(filtro_ano)
    gravar(destino, vistos.values())
    return rotulo, f"{len(vistos)} trabalhos em {time.time()-t0:.0f}s (gasto acumulado US$ {gasto['usd']:.3f})"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--paralelo", type=int, default=4)
    ap.add_argument("--recentes", type=int); ap.add_argument("--anos", nargs="+", type=int)
    ap.add_argument("--fismat", action="store_true")
    a = ap.parse_args()
    if a.fismat:  # carga única da consulta C para todos os anos
        mesclar({w["id"]: w for w in baixar(f"{BR},topics.field.id:!31,{FISMAT}")}); sys.exit()
    if a.recentes:
        mesclar_recentes(a.recentes); sys.exit()
    if a.anos:
        for y in a.anos:
            print(fazer(str(y), f"publication_year:{y}", refazer=True), flush=True)
        sys.exit()
    ano_fim = dt.date.today().year
    tarefas = [("antes-1990", "publication_year:<1990")] + \
              [(str(y), f"publication_year:{y}") for y in range(ano_fim, 1989, -1)]
    def seguro(t):
        try:
            return fazer(*t)
        except SystemExit:
            raise
        except Exception as e:
            return t[0], f"FALHOU: {e}"
    with ThreadPoolExecutor(a.paralelo) as ex:
        for rot, msg in ex.map(seguro, tarefas):
            print(rot, msg, flush=True)
    print(f"fim; gasto total US$ {gasto['usd']:.3f}")
