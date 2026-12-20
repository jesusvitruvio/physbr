"""Titulados (mestrado e doutorado acadêmicos) em Astronomia/Física por instituição e ano,
a partir dos CSV de discentes da CAPES 2013–2024 (formato novo) e 2010–2012 (formato antigo).
Uso: python coleta/capes_titulados.py <pasta com os CSV>"""
import sys, glob, pathlib, pandas as pd
pasta = pathlib.Path(sys.argv[1]); saida = pathlib.Path(__file__).resolve().parents[1] / "dados" / "capes"
partes = []
for f in sorted(glob.glob(str(pasta / "br-capes-colsucup-discentes-20*.csv"))):
    cab = open(f, encoding="latin-1").readline()
    novo = "DS_GRAU_ACADEMICO_DISCENTE" in cab
    cols = ["AN_BASE", "NM_AREA_AVALIACAO", "SG_ENTIDADE_ENSINO", "NM_ENTIDADE_ENSINO", "NM_SITUACAO_DISCENTE"] + \
           (["DS_GRAU_ACADEMICO_DISCENTE"] if novo else ["NM_NIVEL_TITULACAO_DISCENTE"])
    for c in pd.read_csv(f, sep=";", encoding="latin-1", dtype=str, chunksize=200_000, usecols=cols):
        c = c[c.NM_AREA_AVALIACAO.str.contains("ASTRONOMIA", na=False)]
        grau = c[cols[-1]].str.upper()
        sit = c.NM_SITUACAO_DISCENTE.str.upper()
        tit = sit.str.startswith("TITULADO") | (sit.str.contains("MUDAN") & sit.str.contains("COM DEFESA"))
        c = c[tit & grau.isin(["MESTRADO", "DOUTORADO"])].assign(grau=grau)
        partes.append(c[["AN_BASE", "SG_ENTIDADE_ENSINO", "NM_ENTIDADE_ENSINO", "grau"]])
d = pd.concat(partes)
t = d.groupby(["AN_BASE", "SG_ENTIDADE_ENSINO", "NM_ENTIDADE_ENSINO", "grau"]).size().rename("titulados").reset_index()
t.to_csv(saida / "titulados_por_ies.csv", index=False)
print(t.groupby(["AN_BASE", "grau"]).titulados.sum().unstack().to_string())
