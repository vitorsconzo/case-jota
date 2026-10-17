"""Score de conta — mensal + acumulado.

Ideia (desenho acordado):
1. **Nota mensal** por conta×mês (desde que a conta entrou): quão boa a conta foi
   NAQUELE mês, só com indicadores de valor. Mês sem atividade → nota ~0.
2. **Score acumulado** consolida as notas mensais, em duas visões:
   - `score_acum_medio`   = média das notas desde a entrada (meses ausentes contam como ~0,
     então sumir penaliza — visão histórica).
   - `score_acum_recente` = EWMA (meia-vida 2 meses): meses recentes pesam mais (visão do
     estado atual; conta que caiu e voltou sobe de novo).
Assim **churn e early churn emergem** das notas (ausência vira nota 0), sem flag separada.

Indicadores da nota mensal (sub-scores 0–1; contínuos usam a MEDIANA mensal como referência,
via `s = v/(v+mediana)` — 0,5 na mediana, robusto a outliers):
- receita : receita líquida do mês (valor).
- tpv     : TPV total do mês (cartão + Pix) — tamanho.
- mix     : % do TPV no cartão no mês — qualidade (cartão gera receita, Pix ~0).
- d0d1    : liquidação mais rentável no mês (D0=1 · D1=0,5 · sem cartão=0).

Rodar: `python src/score.py` (precisa do cubo; rode `python src/cube.py` antes).
Saídas: outputs/tabelas/score_mensal.csv (conta×mês) e score_contas.csv (acumulado por conta).
"""
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import q  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "tabelas"

# pesos da NOTA MENSAL (somam 1). D0 é a modalidade mais rentável na base
# (margem líquida ~1,06% do TPV cartão vs ~0,96% do D1), por isso ganha mais ponto.
PESOS = {"receita": 0.38, "tpv": 0.23, "mix": 0.23, "d0d1": 0.16}
EWMA_HALFLIFE = 1.0  # meses (visão recente: o último mês pesa ~50%)


def nota_mensal() -> tuple[pd.DataFrame, float, float]:
    d = q('''SELECT conta_id, CD_MES, segmento, canal, "owner" vendedor,
                    tpv_cartao, pix_recebido, (tpv_cartao + pix_recebido) tpv_tot,
                    receita_liquida receita, liquidacao, base_ativa
             FROM cubo ORDER BY conta_id, CD_MES''')

    # referência = mediana MENSAL entre conta-mês com o indicador > 0 (zeros não puxam a régua)
    med_rec = d.loc[d["receita"] > 0, "receita"].median()
    med_tpv = d.loc[d["tpv_tot"] > 0, "tpv_tot"].median()

    rec_pos = d["receita"].clip(lower=0)
    d["s_receita"] = rec_pos / (rec_pos + med_rec)
    d["s_tpv"] = d["tpv_tot"] / (d["tpv_tot"] + med_tpv)
    d["s_mix"] = (d["tpv_cartao"] / d["tpv_tot"]).fillna(0.0)
    d["s_d0d1"] = 0.0
    com_cartao = d["tpv_cartao"] > 0
    d.loc[com_cartao & (d["liquidacao"] == "D0"), "s_d0d1"] = 1.0
    d.loc[com_cartao & (d["liquidacao"] == "D1"), "s_d0d1"] = 0.5

    d["nota_mes"] = (100 * sum(PESOS[k] * d[f"s_{k}"] for k in PESOS)).round(1)
    return d, med_rec, med_tpv


def consolidar(mensal: pd.DataFrame) -> pd.DataFrame:
    m = mensal.sort_values(["conta_id", "CD_MES"])
    g = m.groupby("conta_id", sort=False)
    acc = g.agg(
        segmento=("segmento", "first"), canal=("canal", "first"), vendedor=("vendedor", "first"),
        meses=("nota_mes", "size"),
        meses_sem_atividade=("base_ativa", lambda x: int((x == 0).sum())),
        score_acum_medio=("nota_mes", "mean"),
        nota_ultimo_mes=("nota_mes", "last"),
    )
    # EWMA (recência): valor final da média exponencial das notas (meses recentes pesam mais)
    acc["score_acum_recente"] = g["nota_mes"].apply(
        lambda s: s.ewm(halflife=EWMA_HALFLIFE).mean().iloc[-1])

    acc["score_acum_medio"] = acc["score_acum_medio"].round(1)
    acc["score_acum_recente"] = acc["score_acum_recente"].round(1)
    acc["classe_medio"] = pd.qcut(acc["score_acum_medio"], 4, labels=["D", "C", "B", "A"])
    acc["classe_recente"] = pd.qcut(acc["score_acum_recente"], 4, labels=["D", "C", "B", "A"])
    return acc.sort_values("score_acum_recente", ascending=False).reset_index()


def main():
    mensal, med_rec, med_tpv = nota_mensal()
    acc = consolidar(mensal)
    OUT.mkdir(parents=True, exist_ok=True)

    cols_m = ["conta_id", "CD_MES", "nota_mes", "s_receita", "s_tpv", "s_mix", "s_d0d1",
              "receita", "tpv_tot", "tpv_cartao", "pix_recebido", "liquidacao", "base_ativa",
              "segmento", "canal", "vendedor"]
    mensal.sort_values(["conta_id", "CD_MES"])[cols_m].to_csv(
        OUT / "score_mensal.csv", index=False, encoding="utf-8-sig")
    acc.to_csv(OUT / "score_contas.csv", index=False, encoding="utf-8-sig")

    print(f"referência mensal (mediana): receita R$ {med_rec:.1f} | TPV R$ {med_tpv:,.0f}")
    print(f"conta×mês: {len(mensal)} linhas | contas: {len(acc)}")
    print(f"\nnota mensal — média {mensal['nota_mes'].mean():.1f} "
          f"(ativos: {mensal.loc[mensal['base_ativa'] == 1, 'nota_mes'].mean():.1f} · "
          f"inativos: {mensal.loc[mensal['base_ativa'] == 0, 'nota_mes'].mean():.1f})")
    print("\nacumulado — distribuição:")
    print(acc[["score_acum_medio", "score_acum_recente"]].describe().round(1).to_string())
    print(f"\ncorr médio × recente (rank): "
          f"{acc['score_acum_medio'].rank().corr(acc['score_acum_recente'].rank()):.2f}")

    print("\nTop 5 (por recente):")
    print(acc.head(5)[["conta_id", "score_acum_medio", "score_acum_recente", "meses",
                       "meses_sem_atividade", "segmento"]].to_string(index=False))
    print("\nMédio alto mas recente baixo (perderam fôlego — alvo de win-back):")
    cand = acc[acc["meses"] >= 4].copy()
    cand["gap"] = cand["score_acum_medio"] - cand["score_acum_recente"]
    print(cand.sort_values("gap", ascending=False).head(5)[
        ["conta_id", "score_acum_medio", "score_acum_recente", "meses_sem_atividade",
         "nota_ultimo_mes", "segmento"]].to_string(index=False))

    print("\nComo o sumiço penaliza (contas com ≥2 meses sem atividade):")
    print(acc[acc["meses_sem_atividade"] >= 2][["score_acum_medio", "score_acum_recente"]]
          .describe().loc[["count", "mean"]].round(1).to_string())

    print("\nTrajetória mensal de exemplos (nota_mes por mês):")
    traj = mensal.pivot_table(index="conta_id", columns="CD_MES", values="nota_mes")
    ex = ["C-1235", cand.sort_values("gap", ascending=False)["conta_id"].iloc[0]]
    print(traj.loc[[c for c in ex if c in traj.index]].round(0).to_string())
    print(f"\nsalvo: {OUT / 'score_mensal.csv'}  e  {OUT / 'score_contas.csv'}")


if __name__ == "__main__":
    main()
