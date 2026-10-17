"""Leitura da base do case e cálculo da receita líquida por conta × mês.

Fórmula (aba leia-me):
    Receita líquida = TPV cartão × (taxa − custo) + Pix × taxa Pix − remuneração do parceiro
    custo do cartão = 1,00% (D1) ou 1,40% (D0)

Regras aplicadas (premissas registradas no CONTEXTO.md, seção 13):
- Taxa histórica: em negociação aprovada, a taxa pedida vale a partir do mês seguinte
  ao pedido; antes disso, vale a taxa_atual_pct (leia-me).
- Taxa zero: isenção nas primeiras vendas até R$ 1.000 ou 30 dias. Aproximação mensal:
  no mês de abertura, os primeiros R$ 1.000 de TPV de cartão ficam sem taxa (o custo
  continua existindo).
- Remuneração do parceiro (aba parceiros):
    Rebate      -> % do TPV de cartão (COOPERTAXI, ABRASELAL 0,10%; VALEPAY01 0,15%)
    Overpricing -> 0,30% do TPV de cartão (MERIDIANO; a taxa do cliente já inclui +0,30 p.p.)
    Referral    -> CLUBEBONUS R$ 15 por conta, no mês de abertura;
                   JOTA10 R$ 10 se TPV ≥ R$ 50 no 1º mês, no mês de abertura.
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
XLSX = ROOT / "data" / "base_case_sales_ops.xlsx"

CUSTO = {"D1": 1.00, "D0": 1.40}
REBATE_PCT = {"COOPERTAXI": 0.10, "ABRASELAL": 0.10, "VALEPAY01": 0.15, "MERIDIANO": 0.30}
REFERRAL_FIXO = {"CLUBEBONUS": 15.0, "JOTA10": 10.0}
TAXA_ZERO_LIMITE = 1000.0


def load_raw(path: Path = XLSX) -> dict[str, pd.DataFrame]:
    x = pd.ExcelFile(path)
    contas = x.parse("contas")
    contas["data_abertura"] = pd.to_datetime(contas["data_abertura"])
    contas["mes_abertura"] = contas["data_abertura"].dt.strftime("%Y-%m")
    return {
        "contas": contas,
        "tpv": x.parse("tpv_mensal"),
        "negociacoes": x.parse("negociacoes"),
        "parceiros": x.parse("parceiros"),
    }


def _taxa_historica(base: pd.DataFrame, neg: pd.DataFrame) -> pd.Series:
    """Taxa vigente em cada conta × mês, desfazendo as negociações aprovadas."""
    taxa = base["taxa_cartao_pct"].copy()
    aprov = neg[neg["decisao"] == "aprovada"].sort_values("mes_pedido")
    for r in aprov.itertuples():
        vigencia = (pd.Period(r.mes_pedido, "M") + 1).strftime("%Y-%m")
        mask = (base["conta_id"] == r.conta_id) & (base["mes"] < vigencia)
        taxa[mask] = r.taxa_atual_pct
    return taxa


def build_monthly(raw: dict[str, pd.DataFrame] | None = None) -> pd.DataFrame:
    raw = raw or load_raw()
    c, t, n = raw["contas"], raw["tpv"], raw["negociacoes"]
    df = t.merge(c, on="conta_id", how="left", validate="m:1")

    df["taxa_vigente_pct"] = _taxa_historica(df, n)
    df["custo_pct"] = df["liquidacao"].map(CUSTO)

    primeiro_mes = df["mes"] == df["mes_abertura"]
    isento = np.where(
        primeiro_mes & (df["entrou_com_taxa_zero"] == "sim"),
        np.minimum(df["tpv_cartao"], TAXA_ZERO_LIMITE),
        0.0,
    )
    df["tpv_isento"] = isento

    receita_taxa = (df["tpv_cartao"] - isento) * df["taxa_vigente_pct"] / 100
    custo = df["tpv_cartao"] * df["custo_pct"] / 100
    receita_pix = df["pix_recebido"] * df["taxa_pix_pct"] / 100

    rem_pct = df["invite_code"].map(REBATE_PCT).fillna(0.0)
    rem_var = df["tpv_cartao"] * rem_pct / 100
    rem_fixa = np.where(primeiro_mes, df["invite_code"].map(REFERRAL_FIXO).fillna(0.0), 0.0)
    # JOTA10 só paga se TPV ≥ R$ 50 no 1º mês
    rem_fixa = np.where(
        (df["invite_code"] == "JOTA10") & (df["tpv_cartao"] + df["pix_recebido"] < 50), 0.0, rem_fixa
    )

    df["receita_bruta_cartao"] = receita_taxa
    df["custo_cartao"] = custo
    df["receita_pix"] = receita_pix
    df["remuneracao_parceiro"] = rem_var + rem_fixa
    df["receita_liquida"] = receita_taxa - custo + receita_pix - df["remuneracao_parceiro"]
    return df


if __name__ == "__main__":
    m = build_monthly()
    print(m.groupby("mes")[["tpv_cartao", "pix_recebido", "receita_liquida"]].sum().round(0))
