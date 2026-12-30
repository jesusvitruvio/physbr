# Física no Brasil: acervo, perfil e radar

Site estático (GitHub Pages), atualizado todo dia às 06:17 (horário de Brasília):

- **Acervo** (`/`): trabalhos de física com pelo menos um autor de instituição brasileira,
  com links (DOI, arXiv, versão aberta, OpenAlex) e busca no navegador.
- **Perfil**: produção por ano, definições de física, internacionalização, acesso aberto,
  subáreas, instituições, países parceiros e a ligação com a pós-graduação (CAPES).
- **Radar** (`/radar/`): concursos docentes e oportunidades da SBF e publicações recentes do INSPIRE.
  A aba "Vagas por subárea" soma as vagas por área, separando teóricas de experimentais.

## Definição de "física brasileira"

Um trabalho entra se tem ao menos um autor afiliado a instituição brasileira **e** é de física por:

- **assunto**: a área "Physics and Astronomy" está entre os tópicos do OpenAlex; ou
- **departamento**: a afiliação de um autor brasileiro cita física/physics (sem educação física,
  fisioterapia, físico-química); mede a comunidade, inclui o que físicos publicam fora da física; ou
- **periódico**: saiu num periódico de física matemática (`coleta/periodicos_fisica_matematica.json`).

## Configuração (uma vez)

1. *Settings → Secrets and variables → Actions → New repository secret*:
   nome `OPENALEX_API_KEY`, valor = sua chave do OpenAlex.
2. *Settings → Pages → Source*: **GitHub Actions**.
3. *Actions → Atualizar e publicar → Run workflow* para a primeira execução.

## Onde ficam os dados

- `main`: só código e `dados/capes/titulados_por_ies.csv`.
- ramo `dados`: dados brutos do OpenAlex e do radar, **reescrito a cada execução** (sem histórico),
  para o repositório não crescer todo dia.
- As fatias do site (`docs/dados/`) são geradas a cada execução e vão só para o Pages.

## Atualização

- Diária: trabalhos publicados nos últimos 90 dias (OpenAlex) + radar.
- Domingo: ano corrente e anterior rebaixados inteiros (pega indexação atrasada e correções).
- Custo no OpenAlex: ~US$ 0,01 por dia, ~US$ 0,20 aos domingos; a cota gratuita é US$ 1/dia.
- Pós-graduação: `python coleta/capes_titulados.py <pasta com os CSV de discentes da CAPES>`
  quando a CAPES publicar um novo ano (os CSV têm centenas de MB; não rodam no workflow).

## Vagas por subárea

- `coleta/subareas.py` lê a área e a natureza da vaga por regras; roda junto com o radar todo dia.
- `coleta/curadoria_concursos.json` guarda os concursos revistos um a um (muitos só pelo resumo do post) e manda sobre as regras. É ali
  que se corrige uma área errada, se marca um reanúncio (`mesmo_que`) ou se tira um post da conta (`fora`).
- `python coleta/subareas.py` mostra a tabela; com `--avaliar`, o acerto das regras contra a curadoria.

## Limitações

- As vagas por subárea cobrem só o que a SBF anuncia. Concurso que ainda não foi revisto usa as regras,
  que deixam passar áreas quando o post não as escreve (por exemplo, quando só traz o link do edital).

- O OpenAlex não é completo: perde anais, revistas brasileiras menores e trabalhos antigos; afiliações
  antes de 2000 são falhas. Contra uma amostra do INSPIRE (2017–2019, com DOI/arXiv), 95% estão no acervo.
- Listas do OpenAlex trazem até 100 autores por trabalho: em grandes colaborações, autores brasileiros
  além do centésimo não contam para a definição por departamento.
- Contagens por pessoa não são confiáveis (desambiguação de autores do OpenAlex).
