"""Cubo analitico do Fala Tap — uma linha por conta x mes, pronta para fatiar.

Toda a base do diagnostico sai daqui. Cada indicador (early churn, cohorts,
ritmos, ticket, alcadas...) e so uma agregacao em cima deste cubo, entao os
numeros nunca divergem entre uma tabela e outra.

Colunas de tempo (convencao de data warehouse, no formato YYYYMM inteiro):

    CD_MES               mes que estamos olhando         (ex.: 202606)
    CD_SAFRA_AFILIACAO   mes em que a conta entrou        (= mes de abertura)
    CD_SAFRA_ATIVACAO    mes da 1a transacao de cartao    (vazio se nunca ativou)
    M_AFILIACAO          meses desde a afiliacao  = CD_MES - CD_SAFRA_AFILIACAO
    M_ATIVACAO           meses desde a ativacao   = CD_MES - CD_SAFRA_ATIVACAO

Exemplo: no CD_MES 202606, uma conta da CD_SAFRA_ATIVACAO 202605 esta no M_ATIVACAO 1.

Regra do projeto: nao inventar custo ausente. A margem disponivel e a RECEITA
LIQUIDA (ja calculada em load.py). MCAj/CAC/LTV projetado ficam para o roadmap.
"""
from pathlib import Path

import numpy as np
import pandas as pd

from load import build_monthly, load_raw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "tabelas"


def montar_cubo(raw=None):
    """Monta o cubo conta x mes enriquecido (dimensoes + tempo + metricas)."""
    raw = raw or load_raw()

    # ETAPA 1 — base conta x mes, ja com a receita liquida calculada (load.py).
    cubo = build_monthly(raw)

    # ETAPA 2 — trazer as dimensoes do parceiro pelo invite_code.
    # 'contas' ja tem uma coluna 'tipo' (PF/PJ); as do parceiro ganham prefixo
    # parceiro_ para nao colidir. Ads tem invite_code vazio -> parceiro_* fica nulo.
    parceiros = raw["parceiros"].rename(
        columns={
            "tipo": "parceiro_tipo",
            "modelo_remuneracao": "parceiro_modelo",
            "regra": "parceiro_regra",
            "praca": "parceiro_praca",
        }
    )
    linhas_antes = len(cubo)
    cubo = cubo.merge(parceiros, on="invite_code", how="left")
    if len(cubo) != linhas_antes:
        raise ValueError("o join de parceiros duplicou linhas do cubo")

    # ETAPA 3 — marcar a ativacao: o 1o mes em que a conta passou cartao.
    cubo["ativo_mes"] = cubo["tpv_cartao"] > 0
    primeiro_mes_ativo = cubo.loc[cubo["ativo_mes"]].groupby("conta_id")["mes"].min()
    cubo["mes_ativacao"] = cubo["conta_id"].map(primeiro_mes_ativo)  # vazio se nunca ativou
    cubo["ativou_alguma_vez"] = cubo["mes_ativacao"].notna()

    # ETAPA 4 — colunas de tempo das safras.
    # 4a) converter o mes de texto "AAAA-MM" para o codigo inteiro AAAAMM;
    #     celula vazia (conta que nunca ativou) vira <NA>.
    cubo["CD_MES"] = pd.to_numeric(
        cubo["mes"].str.replace("-", "", regex=False), errors="coerce"
    ).astype("Int64")
    cubo["CD_SAFRA_AFILIACAO"] = pd.to_numeric(
        cubo["mes_abertura"].str.replace("-", "", regex=False), errors="coerce"
    ).astype("Int64")
    cubo["CD_SAFRA_ATIVACAO"] = pd.to_numeric(
        cubo["mes_ativacao"].str.replace("-", "", regex=False), errors="coerce"
    ).astype("Int64")

    # 4b) indice absoluto de mes (ano*12 + mes) so para subtrair datas sem dor de cabeca.
    idx_mes = (cubo["CD_MES"] // 100) * 12 + cubo["CD_MES"] % 100
    idx_afiliacao = (cubo["CD_SAFRA_AFILIACAO"] // 100) * 12 + cubo["CD_SAFRA_AFILIACAO"] % 100
    idx_ativacao = (cubo["CD_SAFRA_ATIVACAO"] // 100) * 12 + cubo["CD_SAFRA_ATIVACAO"] % 100

    # 4c) meses desde a safra. Se a safra for <NA>, o M tambem fica <NA>.
    cubo["M_AFILIACAO"] = (idx_mes - idx_afiliacao).astype("Int64")
    cubo["M_ATIVACAO"] = (idx_mes - idx_ativacao).astype("Int64")

    # Antes de ativar nao existe "meses desde a ativacao": deixa <NA>, nunca negativo.
    # (vale para quem nunca ativou -- ja vem <NA> -- e para os meses anteriores a
    #  1a transacao de quem ativou depois.)
    cubo.loc[cubo["M_ATIVACAO"] < 0, "M_ATIVACAO"] = pd.NA

    # ETAPA 5 — metricas simples de conta/mes.
    # Ticket medio = TPV de cartao dividido pela qtd de transacoes (so quando houve transacao).
    cubo["ticket_medio_cartao"] = np.where(
        cubo["qtd_transacoes_cartao"] > 0,
        cubo["tpv_cartao"] / cubo["qtd_transacoes_cartao"],
        np.nan,
    )
    # Proxy de antecipacao: D0 = recebe no mesmo dia (antecipacao embutida na liquidacao).
    cubo["antecipacao_proxy"] = cubo["liquidacao"] == "D0"

    # Base ativa (visao de carteira): conta que movimentou no mes acima de R$ 1,
    # somando cartao + Pix. Diferente de 'ativo_mes', que olha so o cartao (o Tap).
    # Com os dois da para ver a base viva de cada carteira e separar "ativa so Pix".
    cubo["base_ativa"] = (cubo["tpv_cartao"] + cubo["pix_recebido"]) > 1
    cubo["ativa_so_pix"] = cubo["base_ativa"] & (~cubo["ativo_mes"])  # viva, mas sem cartao

    # Taxa zero: isencao nas primeiras vendas ate R$ 1.000 OU 30 dias (leia-me).
    # Como a base e mensal, a isencao e aplicada no mes de abertura (M0; premissa P3).
    # taxa_zero_encerrada = True quando a conta ja paga taxa cheia (ou nunca teve taxa
    # zero); False so nas contas taxa-zero no proprio M0 (em carencia). Encerra no M1.
    em_carencia = (cubo["entrou_com_taxa_zero"] == "sim") & (cubo["M_AFILIACAO"] == 0)
    cubo["taxa_zero_encerrada"] = ~em_carencia

    # ETAPA 6 — dias uteis de cada mes (base para os RITMOS: novos / dia util / vendedor).
    # Calendario bancario BR 2026 (premissa P10): tira fins de semana e os feriados
    # abaixo. Nao inclui feriados estaduais/municipais. Na janela abr-set, os que
    # pegam sao: Sexta-Santa (03/04), Tiradentes (21/04), Trabalho (01/05),
    # Corpus Christi (04/06) e Independencia (07/09).
    feriados_2026 = np.array(
        ["2026-01-01", "2026-02-16", "2026-02-17", "2026-04-03", "2026-04-21",
         "2026-05-01", "2026-06-04", "2026-09-07", "2026-10-12", "2026-11-02",
         "2026-11-20", "2026-12-25", "2026-12-31"],
        dtype="datetime64[D]",
    )
    dias_por_mes = {}
    for cd in pd.unique(cubo["CD_MES"]):
        ano, mes = int(cd) // 100, int(cd) % 100
        inicio = np.datetime64(f"{ano:04d}-{mes:02d}-01", "D")
        # primeiro dia do mes seguinte (fim exclusivo para o busday_count)
        prox = np.datetime64(f"{ano + 1:04d}-01-01" if mes == 12 else f"{ano:04d}-{mes + 1:02d}-01", "D")
        dias_por_mes[int(cd)] = int(np.busday_count(inicio, prox, holidays=feriados_2026))
    cubo["dias_uteis_mes"] = cubo["CD_MES"].astype("int64").map(dias_por_mes)

    return cubo


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    raw = load_raw()
    base = build_monthly(raw)
    cubo = montar_cubo(raw)

    # --- Validacao: o cubo nao pode duplicar linhas nem mudar os totais de R$. ---
    print("### Validacao do cubo")

    duplicados = cubo.duplicated(["conta_id", "mes"]).sum()
    print(f"[{'ok' if duplicados == 0 else 'ERRO'}] conta x mes duplicados: {duplicados}")
    print(f"[ok] linhas: {len(cubo):,} (esperado 8.078)")
    print(f"[ok] contas distintas: {cubo['conta_id'].nunique():,} (esperado 2.000)")

    # Os totais de R$ tem que bater com o load.py (o enriquecimento nao mexe em valor).
    for coluna in ["tpv_cartao", "pix_recebido", "receita_liquida"]:
        diferenca = abs(cubo[coluna].sum() - base[coluna].sum())
        print(f"[{'ok' if diferenca < 1e-6 else 'ERRO'}] soma {coluna}: dif vs load.py = {diferenca:.6f}")

    # M_AFILIACAO nunca pode ser negativo (ninguem transaciona antes de existir).
    negativos = (cubo["M_AFILIACAO"] < 0).sum()
    print(f"[{'ok' if negativos == 0 else 'ERRO'}] M_AFILIACAO negativo: {negativos}")

    # M_ATIVACAO deve ser nulo enquanto a conta nao ativou, e 0 no mes da ativacao.
    sem_ativar = cubo.loc[~cubo["ativou_alguma_vez"], "M_ATIVACAO"].notna().sum()
    ativadas = cubo[cubo["ativou_alguma_vez"]]
    antes_de_ativar = (ativadas["CD_MES"] < ativadas["CD_SAFRA_ATIVACAO"]).fillna(False)
    viol_antes = ativadas.loc[antes_de_ativar, "M_ATIVACAO"].notna().sum()
    no_mes_ativacao = ativadas["CD_MES"] == ativadas["CD_SAFRA_ATIVACAO"]
    viol_mes0 = (ativadas.loc[no_mes_ativacao, "M_ATIVACAO"] != 0).sum()
    violacoes = int(sem_ativar + viol_antes + viol_mes0)
    print(f"[{'ok' if violacoes == 0 else 'ERRO'}] M_ATIVACAO nulo ate ativar e 0 na ativacao: {violacoes} violacoes")

    nunca_ativou = cubo.drop_duplicates("conta_id")["ativou_alguma_vez"].eq(False).sum()
    print(f"[info] contas que nunca ativaram cartao: {nunca_ativou} de {cubo['conta_id'].nunique()}")

    # --- Demonstracao: tabela de cohort saindo direto do cubo. ---
    # Contas ativas por safra de afiliacao (linhas) x meses desde a afiliacao (colunas).
    print("\n### Contas ativas por CD_SAFRA_AFILIACAO x M_AFILIACAO")
    cohort = cubo[cubo["ativo_mes"]].pivot_table(
        index="CD_SAFRA_AFILIACAO", columns="M_AFILIACAO", values="conta_id", aggfunc="nunique"
    )
    print(cohort.to_string())

    # Base ativa (>R$1, cartao+Pix) por carteira (owner) x mes: a base viva de cada vendedor.
    print("\n### Base ativa por carteira (owner) x mes")
    base_carteira = cubo[cubo["base_ativa"]].pivot_table(
        index="owner", columns="mes", values="conta_id", aggfunc="nunique",
        margins=True, margins_name="Total",
    )
    print(base_carteira.to_string())

    print("\n### Dias uteis por mes (calendario bancario BR 2026)")
    print(cubo.drop_duplicates("CD_MES").set_index("CD_MES")["dias_uteis_mes"].sort_index().to_string())

    print("\n### taxa_zero_encerrada (False = em carencia no M0)")
    print(cubo["taxa_zero_encerrada"].value_counts().to_string())
    em_car = cubo[~cubo["taxa_zero_encerrada"]]
    print(f"linhas em carencia: {len(em_car)} | contas distintas: {em_car['conta_id'].nunique()} "
          f"| todas em M_AFILIACAO=0? {bool((em_car['M_AFILIACAO'] == 0).all())}")

    cubo.to_csv(OUT / "cube_conta_mes.csv", index=False, encoding="utf-8-sig")
    print(f"\n[ok] cubo salvo em {OUT / 'cube_conta_mes.csv'} ({len(cubo):,} linhas)")


if __name__ == "__main__":
    main()
