"""Diagnóstico da carteira — foto geral (baseline) do Fala Tap.

Gera as tabelas de panorama que ancoram o diagnóstico, todas em RECEITA LÍQUIDA
(métrica do case) e com a definição operacional "ativa no mês = TPV cartão > 0".

Mês de referência padrão: set/2026 (último mês; base completa de 2.000 contas).

Saídas (outputs/tabelas/):
    01_evolucao_mensal.csv        — série abr→set: TPV, Pix, receita, take rate, margem
    02_por_canal.csv              — contas, ativação, TPV, receita líquida por canal
    03_por_invite_code.csv        — idem por parceiro/código + remuneração paga
    04_por_segmento.csv           — idem por segmento
    05_por_plano_liquidacao.csv   — taxa mediana e margem por plano × D0/D1
    06_por_owner.csv              — produtividade por vendedor / sem owner
"""
from pathlib import Path

import pandas as pd

from load import build_monthly, load_raw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "tabelas"
MES_REF = "2026-09"


def _metricas(g: pd.DataFrame) -> pd.Series:
    """Agrega um grupo de linhas conta×mês nas métricas padrão do diagnóstico."""
    contas = g["conta_id"].nunique()
    ativas = int((g["tpv_cartao"] > 0).sum())
    tpv = g["tpv_cartao"].sum()
    bruta = g["receita_bruta_cartao"].sum()
    liquida = g["receita_liquida"].sum()
    return pd.Series(
        {
            "contas": contas,
            "ativas_cartao": ativas,
            "ativacao_pct": round(100 * ativas / contas, 1) if contas else 0.0,
            "tpv_cartao": round(tpv, 0),
            "pix_recebido": round(g["pix_recebido"].sum(), 0),
            "receita_liquida": round(liquida, 0),
            "receita_liq_por_conta": round(liquida / contas, 1) if contas else 0.0,
            "remuneracao_parceiro": round(g["remuneracao_parceiro"].sum(), 0),
            "take_rate_pct": round(100 * bruta / tpv, 2) if tpv else 0.0,
            "margem_tpv_pct": round(100 * liquida / tpv, 2) if tpv else 0.0,
        }
    )


def agg_por(df: pd.DataFrame, col: str) -> pd.DataFrame:
    """Aplica as métricas padrão agrupando por `col`, ordenado por receita líquida."""
    out = df.groupby(col, dropna=False).apply(_metricas, include_groups=False)
    return out.sort_values("receita_liquida", ascending=False)


def evolucao_mensal(m: pd.DataFrame) -> pd.DataFrame:
    g = m.groupby("mes").agg(
        tpv_cartao=("tpv_cartao", "sum"),
        pix_recebido=("pix_recebido", "sum"),
        receita_bruta_cartao=("receita_bruta_cartao", "sum"),
        custo_cartao=("custo_cartao", "sum"),
        receita_pix=("receita_pix", "sum"),
        remuneracao_parceiro=("remuneracao_parceiro", "sum"),
        receita_liquida=("receita_liquida", "sum"),
        contas=("conta_id", "nunique"),
    )
    g["ativas_cartao"] = m[m["tpv_cartao"] > 0].groupby("mes")["conta_id"].nunique()
    g["take_rate_pct"] = (100 * g["receita_bruta_cartao"] / g["tpv_cartao"]).round(2)
    g["margem_tpv_pct"] = (100 * g["receita_liquida"] / g["tpv_cartao"]).round(2)
    return g.round(0)


def plano_liquidacao(cut: pd.DataFrame) -> pd.DataFrame:
    """Taxa mediana cobrada e margem por plano × liquidação (no mês de referência)."""
    g = cut.groupby(["plano", "liquidacao"], dropna=False).agg(
        contas=("conta_id", "nunique"),
        taxa_mediana_pct=("taxa_cartao_pct", "median"),
        tpv_cartao=("tpv_cartao", "sum"),
        receita_liquida=("receita_liquida", "sum"),
    )
    g["margem_tpv_pct"] = (100 * g["receita_liquida"] / g["tpv_cartao"]).round(2)
    return g.round({"taxa_mediana_pct": 2, "tpv_cartao": 0, "receita_liquida": 0})


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    raw = load_raw()
    m = build_monthly(raw)
    cut = m[m["mes"] == MES_REF].copy()  # foto do mês de referência

    tabelas = {
        "01_evolucao_mensal": evolucao_mensal(m),
        "02_por_canal": agg_por(cut, "canal"),
        "03_por_invite_code": agg_por(cut, "invite_code"),
        "04_por_segmento": agg_por(cut, "segmento"),
        "05_por_plano_liquidacao": plano_liquidacao(cut),
        "06_por_owner": agg_por(cut, "owner"),
    }

    for nome, tab in tabelas.items():
        tab.to_csv(OUT / f"{nome}.csv", encoding="utf-8-sig")
        print(f"\n### {nome}  (ref: {MES_REF})")
        print(tab.to_string())

    print(f"\n[ok] {len(tabelas)} tabelas salvas em {OUT}")


if __name__ == "__main__":
    main()
