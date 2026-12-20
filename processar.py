"""Monta o acervo e o perfil a partir de dados/brutos/*.jsonl.gz (OpenAlex) e
dados/capes/titulados_por_ies.csv.

Regras
- Inclusão: definição por assunto (área "Physics and Astronomy" em algum tópico) OU por
  departamento (algum autor com instituição brasileira cuja afiliação textual cita física/physics,
  excluídas educação física, fisioterapia, físico-química).
- Preprint fundido: se um preprint tem o mesmo arXiv ou DOI de um trabalho publicado no acervo,
  ele vira link extra do publicado e sai das contagens.
- Categorias: artigo (article, review, letter), conferência, preprint, tese/dissertação,
  livro/capítulo, outros (dataset, software, errata...).
- Perfil: contagem inteira (um trabalho conta 1 para cada instituição brasileira dele).

Saídas: dados/acervo.parquet, docs/dados/anos/<ano>.json, docs/dados/perfil.json,
        docs/dados/indice.json
"""
import gzip, json, glob, re, pathlib, unicodedata, collections, datetime as dt
import pandas as pd

RAIZ = pathlib.Path(__file__).parent
SITE = RAIZ / "docs" / "dados"; (SITE / "anos").mkdir(parents=True, exist_ok=True)
CAT = {"article": "artigo", "review": "artigo", "letter": "artigo", "conference-paper": "conferência",
       "conference-abstract": "conferência", "preprint": "preprint", "dissertation": "tese/dissertação",
       "book": "livro/capítulo", "book-chapter": "livro/capítulo"}
ANO_FECHADO = dt.date.today().year - 1


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9 ]", " ", re.sub(r"\s+", " ", s)).split()


# ---------- carga e deduplicação ------------------------------------------------
regs = {}
for f in sorted(glob.glob(str(RAIZ / "dados" / "brutos" / "*.jsonl.gz"))):
    for linha in gzip.open(f, "rt", encoding="utf-8"):
        w = json.loads(linha)
        regs.setdefault(w["id"], w)
df = pd.DataFrame(regs.values())
df["categoria"] = df.tipo.map(CAT).fillna("outros")
df["internacional"] = df.paises.map(lambda p: any(c != "BR" for c in p))
df["colab_grande"] = df.n_autores >= 100

publicados = df[df.categoria != "preprint"]
por_arxiv = dict(zip(publicados.arxiv.dropna(), publicados[publicados.arxiv.notna()].id))
por_doi = dict(zip(publicados.doi.dropna().str.lower(), publicados[publicados.doi.notna()].id))
pre = df.categoria == "preprint"
alvo = df.loc[pre, "arxiv"].map(por_arxiv).fillna(df.loc[pre, "doi"].str.lower().map(por_doi))
df["fundido_em"] = None
df.loc[alvo.dropna().index, "fundido_em"] = alvo.dropna()
extra = df[df.fundido_em.notna()].groupby("fundido_em").agg(arxiv_extra=("arxiv", "first"), link_extra=("link", "first"))
df = df.join(extra, on="id")
df["arxiv"] = df.arxiv.fillna(df.arxiv_extra)
base = df[df.fundido_em.isna()].copy()
print(f"{len(df)} registros; {df.fundido_em.notna().sum()} preprints fundidos; {len(base)} no acervo")

base["def_assunto"] = base.area31_algum
base["def_depto"] = base.depto_fisica_br
NOMES_FISMAT = set(json.loads((RAIZ / "coleta" / "periodicos_fisica_matematica.json").read_text()))
base["def_periodico"] = base.get("periodico_fismat", pd.Series(False, index=base.index)).fillna(False).astype(bool) \
    | base.veiculo.isin(NOMES_FISMAT)
base["insts"] = base.autores_br.map(lambda a: sorted({i for x in a for i in x["inst"]}))
base.drop(columns=["arxiv_extra"]).to_parquet(RAIZ / "dados" / "acervo.parquet")

# ---------- fatias do site por ano ---------------------------------------------
COLS = ["id", "titulo", "ano", "categoria", "veiculo", "doi", "arxiv", "link", "oa_url", "autores",
        "autores_br", "insts", "subarea", "def", "n_autores", "citacoes"]
indice = {"colunas": COLS, "anos": {}}
base["ano_chave"] = base.ano.where(base.ano >= 1990, 0).fillna(0).astype(int)
for ano, g in base.sort_values("data", ascending=False).groupby("ano_chave"):
    linhas = []
    for r in g.itertuples():
        d = ("a" if r.def_assunto else "") + ("d" if r.def_depto else "") + ("p" if r.def_periodico else "")
        nn = lambda v: None if v is None or (isinstance(v, float) and v != v) else v  # NaN -> null
        linhas.append([r.id, nn(r.titulo), int(r.ano) if pd.notna(r.ano) else None, r.categoria, nn(r.veiculo), nn(r.doi),
                       nn(r.arxiv), nn(r.link), nn(r.oa_url), r.primeiros_autores, [x["nome"] for x in r.autores_br][:8],
                       r.insts[:6], nn(r.subarea), d, int(r.n_autores), int(nn(r.citacoes) or 0)])
    nome = "antes-1990" if ano == 0 else str(ano)
    (SITE / "anos" / f"{nome}.json").write_text(json.dumps(linhas, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    indice["anos"][nome] = len(linhas)
indice["total"] = len(base)
indice["atualizado_em"] = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).isoformat(timespec="minutes")
(SITE / "indice.json").write_text(json.dumps(indice, ensure_ascii=False))

# ---------- perfil ---------------------------------------------------------------
p = base[base.ano.between(1990, ANO_FECHADO)]
art = p[p.categoria == "artigo"]


def serie(mask, df_=art):
    return df_[mask(df_)].groupby("ano").size().reindex(range(1990, ANO_FECHADO + 1), fill_value=0).tolist()


perfil = {"anos": list(range(1990, ANO_FECHADO + 1)), "ano_fechado": ANO_FECHADO}
perfil["artigos_por_definicao"] = {
    "assunto ou departamento": serie(lambda d: d.def_assunto | d.def_depto | d.def_periodico),
    "só assunto (área de física)": serie(lambda d: (d.def_assunto | d.def_periodico) & ~d.def_depto),
    "só departamento de física": serie(lambda d: d.def_depto & ~d.def_assunto),
    "assunto e departamento": serie(lambda d: d.def_assunto & d.def_depto)}
perfil["por_categoria"] = {c: serie(lambda d, c=c: d.categoria == c, p) for c in
                           ["artigo", "conferência", "tese/dissertação", "livro/capítulo", "outros"]}


def frac(col):
    g = art.groupby("ano")[col].mean().reindex(perfil["anos"])
    return [None if pd.isna(x) else round(float(x), 3) for x in g]


perfil["fracao_internacional"] = frac("internacional")
perfil["fracao_acesso_aberto"] = frac("oa")
perfil["fracao_colab_grande"] = frac("colab_grande")
sub = art[art.def_assunto].groupby(["ano", "subarea"]).size().unstack(fill_value=0)
top_sub = sub.sum().sort_values(ascending=False).index[:8]
perfil["subareas"] = {s: sub[s].reindex(perfil["anos"], fill_value=0).tolist() for s in top_sub}
recente = art[art.ano.between(ANO_FECHADO - 9, ANO_FECHADO)]
cont_inst = collections.Counter(i for l in recente.insts for i in l)
perfil["instituicoes_ultimos_10_anos"] = cont_inst.most_common(40)
perfil["periodo_instituicoes"] = [ANO_FECHADO - 9, ANO_FECHADO]
paises = collections.Counter(c for l in recente.paises for c in set(l) if c != "BR")
perfil["paises_parceiros_ultimos_10_anos"] = paises.most_common(15)

# ---------- ligação com a CAPES --------------------------------------------------
cap_f = RAIZ / "dados" / "capes" / "titulados_por_ies.csv"
if cap_f.exists():
    cap = pd.read_csv(cap_f)
    ALIAS = {"OBSERVATORIO NACIONAL": "National Observatory",
             "UNIVERSIDADE ESTADUAL PAULISTA": "Universidade Estadual Paulista (Unesp)",
             "INSTITUTO DE FISICA TEORICA": "Universidade Estadual Paulista (Unesp)",
             "UNIVERSIDADE ESTADUAL DE CAMPINAS": "Universidade Estadual de Campinas (UNICAMP)"}

    def mae(nome):  # instituição-mãe: tira campus, sufixos e "Fundação"
        n = re.split(r"\(|/| - ", str(nome))[0]
        n = " ".join(w for w in norm(n.replace("EST.", "ESTADUAL ")) if w not in {"FUNDACAO"})
        n = n.replace(" JULIO DE MESQUITA FILHO", "")
        if "INSTITUTO DE FISICA TEORICA" in " ".join(norm(nome)):
            n = "INSTITUTO DE FISICA TEORICA"
        return n
    cap["chave"] = cap.NM_ENTIDADE_ENSINO.map(mae)
    oa_nomes = {" ".join(norm(re.sub(r"\(.*?\)", "", n))): n for n in
                collections.Counter(i for l in art.insts for i in l)}
    cap["inst_openalex"] = cap.chave.map(lambda k: ALIAS.get(k) or oa_nomes.get(k))
    cap["SG_ENTIDADE_ENSINO"] = cap.groupby("chave").SG_ENTIDADE_ENSINO.transform(lambda s: s.mode().iat[0])
    cap["NM_ENTIDADE_ENSINO"] = cap.chave.str.title()
    janela = (cap.AN_BASE >= 2013) & (cap.AN_BASE <= 2024)
    cd = cap[janela & (cap.grau == "DOUTORADO")]
    # uma linha por instituição do OpenAlex (campi e institutos somados); rótulo = sigla que mais titulou
    sig = cd.groupby(["inst_openalex", "SG_ENTIDADE_ENSINO"]).titulados.sum().reset_index() \
            .sort_values("titulados").groupby("inst_openalex").SG_ENTIDADE_ENSINO.last()
    dout = cd.groupby("inst_openalex").titulados.sum().reset_index()
    dout["SG_ENTIDADE_ENSINO"] = dout.inst_openalex.map(sig).str.split(r"[-/]").str[0]
    dout["NM_ENTIDADE_ENSINO"] = dout.inst_openalex
    a13 = art[art.ano.between(2013, 2024)]
    prod = collections.Counter(i for l in a13.insts for i in l)
    dout["artigos_2013_2024"] = dout.inst_openalex.map(lambda n: prod.get(n) if isinstance(n, str) else None)
    dout["artigos_por_doutor_titulado"] = (dout.artigos_2013_2024 / dout.titulados).round(1)
    dout = dout.sort_values("titulados", ascending=False)
    casados = dout.inst_openalex.notna()
    perfil["capes"] = {
        "periodo": [2013, 2024],
        "titulados_doutorado_por_ano": cap[janela & (cap.grau == "DOUTORADO")].groupby("AN_BASE").titulados.sum().astype(int).to_dict(),
        "artigos_por_ano": {int(k): int(v) for k, v in a13.groupby("ano").size().items()},
        "por_instituicao": dout.head(30).where(pd.notna(dout.head(30)), None).to_dict("records"),
        "fracao_titulados_com_instituicao_casada": round(float(dout[casados].titulados.sum() / dout.titulados.sum()), 3)}
    dout.to_csv(RAIZ / "dados" / "capes" / "titulados_vs_producao.csv", index=False)
(SITE / "perfil.json").write_text(json.dumps(perfil, ensure_ascii=False, default=int))
print(json.dumps({k: perfil[k] for k in ("fracao_internacional", "fracao_acesso_aberto")}, ensure_ascii=False)[:400])
print("instituições:", perfil["instituicoes_ultimos_10_anos"][:8])
if "capes" in perfil:
    print("casamento CAPES:", perfil["capes"]["fracao_titulados_com_instituicao_casada"])
