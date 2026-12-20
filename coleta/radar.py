"""Coleta diária para o site: concursos/oportunidades (SBF) e publicações recentes com
afiliação brasileira (INSPIRE-HEP). Grava docs/data/*.json, que o site lê.

Uso: python coletar.py            (roda tudo)
     python coletar.py --dias 45  (janela de publicações)

Se uma fonte falha, os dados anteriores dela são mantidos e o erro vai para status.json.
"""
import json, re, sys, time, html, argparse, pathlib, datetime as dt, unicodedata, traceback
import requests
from bs4 import BeautifulSoup

DADOS = pathlib.Path(__file__).resolve().parents[1] / "docs" / "radar" / "data"
DADOS.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "radar-fisica-br (github.com; coleta diaria)", "Accept": "application/json"}
INSPIRE = "https://inspirehep.net/api"
HOJE = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3)))  # horário de Brasília
S = requests.Session(); S.headers.update(UA)


def norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper())


def ler(nome, padrao):
    f = DADOS / nome
    return json.loads(f.read_text()) if f.exists() else padrao


def gravar(nome, obj):
    (DADOS / nome).write_text(json.dumps(obj, ensure_ascii=False, indent=0))


def get(url, **params):
    for tent in range(6):
        try:
            r = S.get(url, params=params, timeout=90)
        except requests.RequestException:
            time.sleep(5 * (tent + 1)); continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(5 * (tent + 1)); continue
        r.raise_for_status(); time.sleep(0.4)
        return r
    raise RuntimeError(f"falhou: {url}")


# ---------------- SBF: concursos e oportunidades ----------------------------
SUBAREAS = [
    ("Ensino de física", r"AREA DE ENSINO|ENSINO DE FISICA|DIDATICA|EDUCACAO EM CIENCIAS"),
    ("Experimental", r"EXPERIMENT|OBSERVACIONAL|INSTRUMENTA|LABORATORIO|MICROSCOP|DIFRACAO|ESPECTROSC|"
                     r"SINTESE|CARACTERIZACAO|FEIXES? DE IONS|RAIOS?[ -]X"),
    ("Partículas e campos", r"PARTICULAS E CAMPOS|TEORIA DE CAMPOS|TEORIA QUANTICA DE CAMPOS|ALTAS ENERGIAS|"
                            r"INTERACOES FORTES|INTERACOES FUNDAMENTAIS|CORDAS|FENOMENOLOGIA|PARTICULAS ELEMENTARES"),
    ("Gravitação e cosmologia", r"GRAVITA|RELATIVIDADE|COSMOLOG"),
    ("Física matemática", r"FISICA MATEMATICA|METODOS MATEMATICOS|MATHEMATICAL PHYSICS"),
    ("Informação e óptica quântica", r"INFORMACAO QUANTICA|OPTICA QUANTICA|OTICA QUANTICA|COMPUTACAO QUANTICA|"
                                     r"TECNOLOGIAS QUANTICAS"),
    ("Matéria condensada", r"MATERIA CONDENSADA|ESTADO SOLIDO|SOLIDOS|MATERIAIS|NANO"),
    ("Astrofísica", r"ASTROFIS|ASTRONOM"),
    ("Estatística e computacional", r"ESTATISTICA|SISTEMAS COMPLEXOS|BIOFIS|COMPUTACIONAL|FISICA E BIOLOGIA"),
    ("Óptica e fotônica", r"OPTICA|FOTONICA|LASER"),
    ("Nuclear e física médica", r"NUCLEAR|FISICA MEDICA|RADIOLOG|DOSIMETR"),
    ("Física teórica (geral)", r"FISICA TEORICA"),
    ("Física geral", r"FISICA GERAL|FISICA BASICA"),
]
DOCENTE_TITULO = re.compile(r"PROFESSOR|DOCENTE|MAGISTERIO|CONCURSO|TENURE")
DOCENTE_TEXTO = re.compile(r"(CARGO|VAGAS?|CONTRATACAO|PROVIMENTO|CONCURSO|SELECAO|PROCESSO SELETIVO)[^.]{0,80}"
                           r"(PROFESSOR|DOCENTE|MAGISTERIO)|PROFESSOR (ADJUNTO|ASSISTENTE|DOUTOR|EFETIVO|"
                           r"SUBSTITUTO|VISITANTE|TITULAR|ASSOCIADO|DO MAGISTERIO)")
POSDOC = re.compile(r"POS-?DOUTORAD|POS DOC|POSDOC|POSTDOC")
DISCENTE = re.compile(r"PROCESSO SELETIVO (PARA )?(O )?(MESTRADO|DOUTORADO)|SELECAO (AO|PARA O|DE) (MESTRADO|DOUTORADO)|"
                      r"SELETIVO.{0,40}(POS-?GRADUACAO|MESTRADO|DOUTORADO)|PROCESSO SELETIVO UNIFICADO|"
                      r"INICIACAO CIENTIFICA|BOLSA DE (MESTRADO|DOUTORADO)")
TIPO = [("Substituto", r"SUBSTITUT|TEMPORARI"), ("Visitante", r"VISITANTE"),
        ("Jovem pesquisador", r"TENURE|JOVEM PESQUISADOR|JOVENS PROFESSORES")]
NUM_EXT = {"UMA": 1, "UM": 1, "DUAS": 2, "DOIS": 2, "TRES": 3, "QUATRO": 4, "CINCO": 5, "SEIS": 6,
           "SETE": 7, "OITO": 8, "NOVE": 9, "DEZ": 10}
NVAGAS = re.compile(r"\b(\d{1,2}|" + "|".join(NUM_EXT) + r")\s+(?:\(\w+\)\s+)?VAGAS?\b")
PRAZO = re.compile(r"(?:ATE|ATE O DIA|ATE DIA|PRAZO[^0-9]{0,20})\s*(\d{1,2})\s*(?:DE\s+)?(JANEIRO|FEVEREIRO|MARCO|ABRIL|MAIO|"
                   r"JUNHO|JULHO|AGOSTO|SETEMBRO|OUTUBRO|NOVEMBRO|DEZEMBRO|/\s*\d{1,2})(?:\s*(?:DE\s+|/\s*)(\d{4}))?")
MESES = {m: i for i, m in enumerate("JANEIRO FEVEREIRO MARCO ABRIL MAIO JUNHO JULHO AGOSTO SETEMBRO OUTUBRO NOVEMBRO DEZEMBRO".split(), 1)}


def prazo(t, data_post):
    ano_post = data_post[:4]
    m = PRAZO.search(t)
    if not m:
        return None
    d, mes, ano = m.groups()
    mes = MESES.get(mes) or int(mes.strip("/ "))
    ano = int(ano) if ano else int(ano_post)
    try:
        data = dt.date(ano, mes, int(d))
    except ValueError:
        return None
    if not m.group(3) and data < dt.date.fromisoformat(data_post):  # sem ano e antes do post: ano seguinte
        data = data.replace(year=ano + 1)
    return data.isoformat()


def classificar_post(x):
    titulo = html.unescape(x["title"]["rendered"])
    texto = BeautifulSoup(x["content"]["rendered"], "html.parser").get_text(" ")
    t = norm(titulo + " " + texto)
    item = dict(id=f"sbf-{x['id']}", data=x["date"][:10], titulo=titulo, link=x["link"],
                resumo=re.sub(r"\s+", " ", texto).strip()[:320])
    if DISCENTE.search(t):
        return "oportunidade", {**item, "tipo": "Seleção de pós-graduação"}
    if POSDOC.search(t):
        return "oportunidade", {**item, "tipo": "Pós-doutorado"}
    if not (DOCENTE_TITULO.search(norm(titulo)) or DOCENTE_TEXTO.search(t)):
        return "oportunidade", {**item, "tipo": "Outros"}
    m = NVAGAS.search(t)
    n = (NUM_EXT.get(m.group(1)) or int(m.group(1))) if m else None
    if n and n > 10:
        n = None  # número do edital inteiro, não da física
    achadas = [nome for nome, rx in SUBAREAS if re.search(rx, t)]
    return "concurso", {**item, "tipo": next((n_ for n_, rx in TIPO if re.search(rx, t)), "Efetivo"),
                        "vagas": n, "subarea": achadas[0] if achadas else "Não classificado",
                        "subareas": achadas, "prazo": prazo(t, x["date"][:10])}


def sbf():
    wp = "https://www.sbfisica.org.br/v1/sbf/wp-json/wp/v2"
    posts = {}
    for cat in (455, 457, 456, 454, 459):  # concursos, vagas, processos-seletivos, oportunidades, editais
        p = 1
        while True:
            r = S.get(f"{wp}/posts", params={"categories": cat, "per_page": 100, "page": p,
                                             "_fields": "id,date,link,title,content"}, timeout=90)
            if r.status_code != 200:
                break
            for x in r.json():
                posts[x["id"]] = x
            if p >= int(r.headers.get("X-WP-TotalPages", 1)):
                break
            p += 1; time.sleep(1)
    if not posts:
        raise RuntimeError("SBF não devolveu nenhum post")
    conc, opor = [], []
    for x in posts.values():
        tipo, item = classificar_post(x)
        (conc if tipo == "concurso" else opor).append(item)
    return conc, opor


# ---------------- INSPIRE: publicações com afiliação brasileira ---------------
def instituicoes():
    cache = ler("instituicoes_br.json", None)
    if cache and cache["data"] >= (HOJE - dt.timedelta(days=7)).date().isoformat():
        return cache["itens"]
    itens, p = [], 1
    while True:
        js = get(f"{INSPIRE}/institutions", q="addresses.country_code:BR", size=250, page=p,
                 fields="control_number,legacy_ICN").json()
        itens += [dict(id=h["metadata"]["control_number"], nome=h["metadata"].get("legacy_ICN"))
                  for h in js["hits"]["hits"]]
        if p * 250 >= js["hits"]["total"]:
            break
        p += 1
    gravar("instituicoes_br.json", {"data": HOJE.date().isoformat(), "itens": itens})
    return itens


def paginar(q, fields):
    p = 1
    while True:
        js = get(f"{INSPIRE}/literature", q=q, size=250, page=p, sort="mostrecent", fields=fields).json()
        yield from (h["metadata"] for h in js["hits"]["hits"])
        if p * 250 >= min(js["hits"]["total"], 10_000) or not js["hits"]["hits"]:
            break
        p += 1


def publicacoes(dias):
    inst = instituicoes()
    br = {i["id"]: i["nome"] for i in inst}
    desde = (HOJE - dt.timedelta(days=dias)).date().isoformat()
    base = "control_number,titles.title,author_count,earliest_date,arxiv_eprints,inspire_categories,collaborations.value,dois.value,document_type"
    out = {}
    ids = list(br)
    for k in range(0, len(ids), 20):  # lotes maiores dão 502 no INSPIRE
        ors = " or ".join(f"authors.affiliations.record.$ref:{i}" for i in ids[k:k + 20])
        for faixa, campos in (("ac 1->50", base + ",authors.full_name,authors.affiliations.record"),
                              ("ac > 50", base)):
            for m in paginar(f"({ors}) and de > {desde} and {faixa}", campos):
                cn = m["control_number"]
                if cn in out:
                    continue
                autores = m.get("authors") or []
                br_aut, br_inst = [], []
                for a in autores:
                    insts = [br[int(af["record"]["$ref"].rstrip("/").split("/")[-1])]
                             for af in a.get("affiliations") or []
                             if (af.get("record") or {}).get("$ref")
                             and int(af["record"]["$ref"].rstrip("/").split("/")[-1]) in br]
                    if insts:
                        br_aut.append(a.get("full_name")); br_inst += insts
                arx = (m.get("arxiv_eprints") or [{}])[0]
                out[cn] = dict(
                    id=f"inspire-{cn}", data=(m.get("earliest_date") or "")[:10],
                    titulo=(m.get("titles") or [{}])[0].get("title", ""),
                    autores=[a.get("full_name") for a in autores[:6]], n_autores=m.get("author_count"),
                    autores_br=br_aut[:8], instituicoes_br=sorted(set(br_inst))[:8],
                    colaboracao=", ".join(c["value"] for c in m.get("collaborations") or []),
                    arxiv=arx.get("value"), categoria_arxiv=(arx.get("categories") or [None])[0],
                    categorias=[c["term"] for c in m.get("inspire_categories") or []],
                    doi=(m.get("dois") or [{}])[0].get("value"),
                    tipo=(m.get("document_type") or [""])[0],
                    link=f"https://inspirehep.net/literature/{cn}")
    return sorted(out.values(), key=lambda x: x["data"], reverse=True)


# ---------------- costura -----------------------------------------------------
def com_primeira_vez(novos, antigos):
    """Marca a data em que cada item apareceu pela primeira vez. Na primeira coleta
    (sem arquivo anterior) nada é 'novo': tudo recebe 'carga inicial'."""
    vistos = {x["id"]: x.get("visto_em") for x in antigos}
    hoje = HOJE.date().isoformat() if antigos else "carga inicial"
    for x in novos:
        x["visto_em"] = vistos.get(x["id"]) or hoje
    return novos


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--dias", type=int, default=45)
    dias = ap.parse_args().dias
    status = {"atualizado_em": HOJE.isoformat(timespec="minutes"), "fontes": {}}
    try:
        conc, opor = sbf()
        conc = com_primeira_vez(sorted(conc, key=lambda x: x["data"], reverse=True), ler("concursos.json", []))
        opor = com_primeira_vez(sorted(opor, key=lambda x: x["data"], reverse=True), ler("oportunidades.json", []))
        gravar("concursos.json", conc); gravar("oportunidades.json", opor)
        status["fontes"]["SBF"] = {"ok": True, "itens": len(conc) + len(opor)}
    except Exception as e:
        traceback.print_exc()
        status["fontes"]["SBF"] = {"ok": False, "erro": f"{type(e).__name__}: {e}"[:200]}
    try:
        pubs = com_primeira_vez(publicacoes(dias), ler("publicacoes.json", []))
        gravar("publicacoes.json", pubs)
        status["fontes"]["INSPIRE"] = {"ok": True, "itens": len(pubs), "janela_dias": dias}
    except Exception as e:
        traceback.print_exc()
        status["fontes"]["INSPIRE"] = {"ok": False, "erro": f"{type(e).__name__}: {e}"[:200]}
    gravar("status.json", status)
    print(json.dumps(status, ensure_ascii=False, indent=1))
