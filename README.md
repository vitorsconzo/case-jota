# Case Jota — Inteligência Comercial (Fala Tap)

Análise de Sales Ops sobre a base do case da **Jota** (produto **Fala Tap** — transforma o celular em
maquininha tap-to-pay). Tudo **roda sobre os dados**: um cubo analítico `conta × mês` alimenta queries
em SQL (DuckDB) e dois notebooks que contam a história com gráficos.

Toda métrica de oportunidade está em **receita líquida** (fórmula do *leia-me*: `TPV cartão × (taxa − custo)
+ Pix × taxa_Pix − remuneração do parceiro`). Números auditados contra `src/load.py` (fonte).

## Entregáveis

| Arquivo | O que é |
|---|---|
| **`examples/diagnostico.ipynb`** | Diagnóstico da carteira → 2 dores, 3 oportunidades dimensionadas e um **forecast até dez/26** (inércia × com ações, com sazonalidade). Cada slide tem título-conclusão + "Raciocínio" + "A conta". |
| **`examples/relatorio_mensal.ipynb`** | Relatório de performance (mensal, atualizável semanalmente): **Parte A — Conquista** (produtividade/ritmo por colaborador, TPV e receita por safra/vendedor/canal/parceiro) e **Parte B — Carteira** (tamanho, churn, TPV/receita por mês + acumulado, composição). Anexo "sem Pix / só cartão". |
| **`examples/exemplo_db.ipynb`** | Exemplo de estudo com `db.q("...")` (SQL + pandas). |
| **`docs/GLOSSARIO.md`** | Dicionário das colunas do cubo + queries dos indicadores. |

## Estrutura

```
src/
  load.py        # leitura da base + receita líquida por conta×mês (premissas P1–P5)
  cube.py        # monta o cubo analítico conta×mês (safras CD_/M_, base ativa, dias úteis…)
  db.py          # db.q("SELECT …") -> DataFrame (DuckDB sobre o cubo)
  run_sql.py     # roda arquivos .sql
  diagnostics.py # tabelas-base do diagnóstico
sql/             # queries de estudo comentadas (indicadores, temporais, conquista_carteira, ritmo)
docs/            # GLOSSARIO.md
examples/        # notebooks (diagnóstico, relatório, exemplo_db)
data/            # base_case_sales_ops.xlsx
```

## Como rodar

Requer **Python 3.12+**.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (no Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt

python src/cube.py                # gera outputs/tabelas/cube_conta_mes.csv (valida contra load.py)
```

Depois, abra os notebooks em `examples/` (VS Code / Jupyter). O `db.q()` lê o cubo gerado acima.

## Premissas-chave

- **Receita líquida** já pronta no cubo (não recomputar da taxa). Custo do cartão 1,00% (D1) / 1,40% (D0).
- **M é 0-indexado** (M0 = mês de referência). `M_ATIVACAO` é nulo antes de ativar.
- **Base ativa** (carteira) = `(TPV cartão + Pix) > R$ 1`; **ativa no cartão** = `TPV cartão > 0`.
- **Abril** inclui base legada (contas pré-abril marcadas em abr): as leituras de ativação começam em **maio**.
- Dados externos (TAM, sazonalidade Q4) vêm de pesquisa pública e estão marcados como tal nos slides.

## Onde usei IA

Desenvolvido com **Claude Code** como par de análise: construção do cubo e das queries, geração dos
notebooks (storyline + gráficos), e validação cruzada (totais do cubo = `load.py`, SQL = pandas). As
decisões de método, premissas e recortes foram revisadas e ajustadas manualmente a cada etapa.
