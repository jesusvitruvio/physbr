"""Subárea de cada concurso e contagem de vagas por subárea.

Três passos, nesta ordem:
1. regras: áreas (várias por concurso) e natureza (teórica, experimental, ambas), lidas do texto;
2. curadoria: coleta/curadoria_concursos.json, revista um a um, manda sobre as regras;
3. repetidos: o mesmo concurso anunciado mais de uma vez conta uma vez só.

Uso: python coleta/subareas.py              (tabela com os dados de docs/radar/data)
     python coleta/subareas.py --avaliar    (acerto das regras contra a curadoria)
"""
import re, json, pathlib, argparse, unicodedata, collections, datetime as dt

AQUI = pathlib.Path(__file__).resolve().parent
DADOS = AQUI.parent / "docs" / "radar" / "data"
CURADORIA = AQUI / "curadoria_concursos.json"
SEM_AREA = "Não informada"
GERAL = "Física geral (sem subárea)"

AREAS = [  # nome, padrão (texto sem acento, em maiúsculas)
    ("Gravitação", r"GRAVITA(?!CAO UNIVERSAL)|RELATIVIDADE GERAL|BURACOS? NEGROS?"),
    ("Cosmologia", r"COSMOLOG"),
    ("Partículas e campos", r"PARTICULAS|TEORIAS? (QUANTICA )?DE CAMPOS|ALTAS ENERGIAS|INTERACO?A?E?S? FORTES?|"
                            r"INTERACOES FUNDAMENTAIS|MODELO PADRAO|TEORIA DE CORDAS|NEUTRINO"),
    ("Física matemática", r"FISICA[- ]MATEMATICA|MATHEMATICAL PHYSICS"),
    ("Informação e óptica quântica", r"INFORMACAO (E COMPUTACAO )?QUANTICA|O[P]?TICA (OU INFORMACAO )?QUANTICAS?|"
                                     r"COMPUTACAO QUANTICA|TECNOLOGIAS QUANTICAS|COMUNICACO?A?E?S? QUANTICAS?"),
    ("Física estatística e sistemas complexos", r"FISICA ESTATISTICA|MECANICA ESTATISTICA|SISTEMAS COMPLEXOS|"
                                                r"NAO[- ]LINEAR|CAOTICO|\bCAOS\b"),
    ("Matéria condensada e materiais", r"MATERIA CONDENSADA|ESTADO SOLIDO|FISICA DOS SOLIDOS|FISICA DE MATERIAIS|"
                                       r"FISICA DOS MATERIAIS|CIENCIA DOS MATERIAIS|MATERIAIS|SEMICONDUTOR|SUPERFICIE|"
                                       r"MAGNETISMO|FLUIDOS COMPLEXOS|RAIOS?[ -]X"),
    ("Óptica e fotônica", r"\bO[P]?TICA\b(?! (OU INFORMACAO )?QUANTICA)(?! E INFORMACAO QUANTICA)|FOTONICA|LASER"),
    ("Atômica e molecular", r"ATOMICA"),
    ("Astrofísica e astronomia", r"ASTROFIS|ASTRONOM|ASTROPARTICULA"),
    ("Nuclear e hádrons", r"FISICA NUCLEAR|HADRON"),
    ("Plasmas", r"PLASMA"),
    ("Física médica", r"FISICA MEDICA|RADIOTERAPIA|RADIODIAGNOSTICO|DOSIMETR"),
    ("Biofísica", r"BIOFISICA|BIOLOGIA ESTRUTURAL|FISICA E BIOLOGIA"),
    ("Física computacional", r"FISICA COMPUTACIONAL|APRENDIZADO DE MAQUINA"),
    ("Geofísica e atmosfera", r"GEOFISICA|FISICA DA ATMOSFERA|METEOROLOG|CLIMA E TEMPO"),
    ("Física aplicada e engenharia", r"ENGENHARIA FISICA|FISICA APLICADA"),
    ("Ensino de física", r"ENSINO DE FISICA|ENSINO DA FISICA|AREA DE ENSINO|EDUCACAO EM CIENCIAS|ENSINO DE CIENCIAS"),
    (GERAL, r"FISICA GERAL|FISICA BASICA|AREA DE FISICA\b(?! D)"),
]
NOMES = [n for n, _ in AREAS] + [SEM_AREA]
TEORICA = re.compile(r"TEORIC[OA]|\bTEORIA|FENOMENOLOG|CAMPOS EFETIV")
EXPERIMENTAL = re.compile(r"EXPERIMENTA(L|IS)|OBSERVACIONAL|INSTRUMENTA|MICROSCOP|DIFRACAO")
# nomes que contêm uma área mas não dizem a área da vaga
RUIDO = re.compile(
    r"(DEPARTAMENTO|INSTITUTO|PROGRAMA|FACULDADE|ESCOLA|CENTRO|COORDENACAO|BACHARELADO|LICENCIATURA)\s+(DE|EM|DA|DO)\s+"
    r"(POS-GRADUACAO\s+EM\s+)?(CIENCIAS?\s+(E\s+)?)?FISICA(\s+(TEORICA(\s+E\s+EXPERIMENTAL)?|MATEMATICA|EXPERIMENTAL|"
    r"GERAL|APLICADA|NUCLEAR|DOS\s+(SOLIDOS|MATERIAIS(\s+E\s+MECANICA)?)|DO\s+ESTADO\s+SOLIDO))?|"
    r"(GRADUACAO|MESTRADO|DOUTORADO|TITULO DE DOUTOR|DOUTOR)\s+(\([^)]*\)\s+)?EM\s+[^.;:]{0,160}|"
    r"SOCIEDADE BRASILEIRA DE FISICA|COMPUTACIONALMENTE")
TRECHO = re.compile(r"(?:SUB-?AREAS?|AREAS?(?: DE CONHECIMENTO| DO CONHECIMENTO)?|CAMPOS DE CONHECIMENTO|ESPECIALIDADE|"
                    r"ENFASE)\b.{0,220}")
EXTERIOR = re.compile(r"\bCHILE\b|\bUSM\b|\bMEXICO\b|\bPORTUGAL\b|\bARGENTINA\b|UNIVERSITY OF")
EDITAL = re.compile(r"EDITAL[^0-9]{0,24}(\d{1,4})\s*[/.-]\s*(?:20)?(\d{2})\b")
SIGLA = re.compile(r"\b(UF[A-Z]{1,5}|UNB|USP|UNESP|UNICAMP|UNIFESP|UERJ|UEL|UEM|UDESC|UTFPR|ITA|CBPF|INPE|UNIR|UNIFAL|"
                   r"UNIFEI|UNIPAMPA|UNIVASF|UNILA|UNILAB|UECE|UEFS|UESB|UESC|UEPG|FURG)\b")


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", s)


def achar(t):
    return [n for n, rx in AREAS if re.search(rx, t)]


def natureza(t):
    teo, exp = bool(TEORICA.search(t)), bool(EXPERIMENTAL.search(t))
    return "ambas" if teo and exp else "teórica" if teo else "experimental" if exp else None


def classificar(titulo, texto):
    """Áreas e natureza pelas regras. Procura no título, depois nos trechos que falam de área
    e só por último no texto todo; 'origem' diz de onde saiu (a última é a menos confiável)."""
    ti, tx = (RUIDO.sub(" ", norm(s)) for s in (titulo, texto))
    trechos = " | ".join(m.group(0) for m in TRECHO.finditer(tx))
    for origem, t in (("título", ti), ("trecho de área", trechos), ("texto", tx)):
        areas = achar(t)
        especificas = [a for a in areas if a != GERAL]
        if especificas:
            return dict(areas=especificas, natureza=natureza(ti + " " + trechos), origem=origem)
        if areas and origem != "título":
            return dict(areas=areas, natureza=natureza(ti + " " + trechos), origem=origem)
    return dict(areas=[], natureza=natureza(ti + " " + trechos), origem=None)


def ler_curadoria():
    if not CURADORIA.exists():
        return {}
    cur = {k: v for k, v in json.loads(CURADORIA.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    for k, v in cur.items():
        assert sum(c in v for c in ("vagas", "mesmo_que", "fora")) == 1, f"{k}: use só um de vagas, mesmo_que, fora"
        for s in v.get("vagas", []):
            ruins = set(s["areas"]) - set(NOMES)
            assert not ruins, f"{k}: área desconhecida {ruins}"
            assert s.get("natureza") in (None, "teórica", "experimental", "ambas"), f"{k}: natureza inválida"
        assert "mesmo_que" not in v or "vagas" in cur.get(v["mesmo_que"], {}), f"{k}: mesmo_que sem vagas"
    return cur


def chave_edital(x):
    t = norm(x["titulo"] + " " + x["resumo"])
    e, s = EDITAL.search(t), SIGLA.search(t)
    return (s.group(1), int(e.group(1)), e.group(2)) if e and s else None


def enriquecer(concursos):
    """Acrescenta a cada concurso: vagas_por_area, areas, natureza, conferido e, quando for o caso,
    mesmo_que (reanúncio) ou fora (não entra na contagem, com o motivo)."""
    cur, vistos, titulos = ler_curadoria(), {}, {}
    for x in sorted(concursos, key=lambda x: (x["data"], x["id"])):  # o primeiro anúncio é o que conta
        x.pop("mesmo_que", None); x.pop("fora", None)
        regra = x.get("regra") or classificar(x["titulo"], x["resumo"])
        c = cur.get(x["id"])
        x["regra"], x["conferido"] = regra, c is not None
        if c:
            x["tipo"] = c.get("tipo", x["tipo"])
            slots = (cur[c["mesmo_que"]] if "mesmo_que" in c else c).get("vagas", [])
            for k in ("mesmo_que", "fora"):
                if k in c:
                    x[k] = c[k]
        else:
            slots = [dict(areas=regra["areas"], natureza=regra["natureza"], n=x.get("vagas") or 1)]
            if EXTERIOR.search(norm(x["titulo"] + " " + x["resumo"])):
                x["fora"] = "exterior"
        ed, ti = chave_edital(x), (norm(x["titulo"]), x["tipo"])
        if not c:
            ant = vistos.get(ed) if ed else None
            if not ant and ti in titulos:
                a = titulos[ti]
                if (dt.date.fromisoformat(x["data"]) - dt.date.fromisoformat(a["data"])).days <= 120:
                    ant = a
            if ant and "fora" not in x and ant["regra"]["areas"] == regra["areas"]:
                x["mesmo_que"] = ant.get("mesmo_que", ant["id"])
        if ed:
            vistos.setdefault(ed, x)
        titulos[ti] = x
        x["vagas_por_area"] = [dict(areas=s["areas"], natureza=s.get("natureza"), n=s.get("n", 1)) for s in slots]
        x["areas"] = [n for n in NOMES if any(n in s["areas"] for s in slots)]
        nats = {s.get("natureza") for s in slots}
        x["natureza"] = nats.pop() if len(nats) == 1 else None
        if x.get("mesmo_que") and regra["areas"] and set(regra["areas"]) < set(x["areas"]):
            x["areas"], x["natureza"] = regra["areas"], regra["natureza"]  # reanúncio de só uma das vagas
    return concursos


def contar(concursos):
    """Uma linha por (ano, tipo, área, natureza, exclusiva). Vaga aberta a várias áreas aparece
    em cada uma delas como não exclusiva; por isso a soma das áreas passa do total de vagas."""
    cont, total = collections.Counter(), collections.Counter()
    for x in concursos:
        if x.get("fora") or x.get("mesmo_que"):
            continue
        ano = int(x["data"][:4])
        for s in x["vagas_por_area"]:
            areas = s["areas"] or [SEM_AREA]
            total[ano, x["tipo"]] += s["n"]
            for a in areas:
                cont[ano, x["tipo"], a, s["natureza"], len(areas) == 1] += s["n"]
    validos = [x for x in concursos if not x.get("fora") and not x.get("mesmo_que")]
    return dict(
        linhas=[dict(zip(("ano", "tipo", "area", "natureza", "exclusiva"), k), n=n)
                for k, n in sorted(cont.items(), key=lambda kv: tuple(map(str, kv[0])))],
        totais=[dict(ano=a, tipo=t, n=n) for (a, t), n in sorted(total.items())],
        concursos=len(validos), conferidos=sum(x["conferido"] for x in validos),
        repetidos=sum(bool(x.get("mesmo_que")) for x in concursos),
        fora=sum(bool(x.get("fora")) for x in concursos),
        desde=min((x["data"] for x in concursos), default=None))


def tabela(cont, tipos=("Efetivo",)):
    linhas = [l for l in cont["linhas"] if l["tipo"] in tipos]
    soma = lambda a, f: sum(l["n"] for l in linhas if l["area"] == a and f(l))
    out = [(a, soma(a, lambda l: l["exclusiva"]), soma(a, lambda l: not l["exclusiva"]),
            soma(a, lambda l: l["natureza"] == "teórica"), soma(a, lambda l: l["natureza"] == "experimental"),
            soma(a, lambda l: l["natureza"] in (None, "ambas"))) for a in NOMES]
    return sorted((l for l in out if l[1] + l[2]), key=lambda l: (l[0] == SEM_AREA, -l[1], -l[2]))


def avaliar(concursos):
    """Compara as regras com a curadoria, só nos concursos conferidos que têm área informada."""
    n = exatos = tp = fp = fn = 0
    for x in concursos:
        real = {a for s in x["vagas_por_area"] for a in s["areas"]}
        if not x["conferido"] or x.get("fora") or not real:
            continue
        prev = set(x["regra"]["areas"])
        n += 1; exatos += prev == real
        tp += len(prev & real); fp += len(prev - real); fn += len(real - prev)
        if prev != real:
            print(f"  {x['id']} regras={sorted(prev)} conferido={sorted(real)}")
    print(f"{n} posts conferidos; áreas idênticas em {exatos}; precisão {tp/(tp+fp):.0%}, cobertura {tp/(tp+fn):.0%}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--avaliar", action="store_true")
    ap.add_argument("--dados", default=DADOS, type=pathlib.Path)
    args = ap.parse_args()
    conc = enriquecer(json.loads((args.dados / "concursos.json").read_text(encoding="utf-8")))
    if args.avaliar:
        avaliar(conc)
    else:
        c = contar(conc)
        print(f"{c['concursos']} concursos desde {c['desde']} ({c['conferidos']} conferidos), "
              f"{c['repetidos']} repetidos e {c['fora']} fora da contagem")
        print(f"\nVagas efetivas: {sum(t['n'] for t in c['totais'] if t['tipo'] == 'Efetivo')}")
        print(f"{'subárea':42}{'só dela':>8}{'divid.':>8}{'teór.':>7}{'exper.':>8}{'aberta':>8}")
        for a, *v in tabela(c):
            print(f"{a:42}{v[0]:8}{v[1]:8}{v[2]:7}{v[3]:8}{v[4]:8}")
