"""Lista semanal de ação por vendedor — o que chega na segunda-feira.

Onde o **score de conta** (src/score.py) entra: (1) a **classe** separa Proteger (A/B) de Acompanhar; (2) a
**flag de cross-sell** (Pix > cartão) muda a ação das contas ativas; (3) a classe e a nota no histórico vão no motivo
do win-back ("vale a ligação"); (4) no agente, a classe no histórico decide o **canal** (A/B → vendedor, C/D → Jota).
A queda em si vem do TPV, não do score: o score satura nas contas grandes e não antecipa quedas (backtest P17).

A partir do **score de conta** + o **estado atual** de cada conta (no cubo),
cada conta recebe uma **situação de ação**, com motivo legível, ação sugerida, valor em jogo
e prioridade. A lista de cada vendedor é **agrupada por situação** (da mais urgente para a
menos) e, dentro de cada grupo, ordenada por prioridade.

Situações (uma por conta, na ordem de precedência):
- **Ativar no M0 (janela)**         : abriu a conta no mês e ainda não vendeu no cartão. Na base, **a ativação
                                      acontece no M0**: das 421 contas (safras mai–ago) que não ativaram no M0, só 12
                                      (~3%) ativaram depois (8 no M1) → é a janela.
                                      Dono: o **Jota** (agente direto no WhatsApp guia a 1ª venda).
- **Ativar no M1 (última chamada)** : passou o M0 sem vender no cartão. A responsabilidade passa para **quem
                                      trouxe a venda** (vendedor ou parceiro; Ads/indicação seguem com o Jota).
- **Win-back (queda forte)**        : ativa no cartão, mas o TPV cartão caiu >60% vs a média dos 2 meses
                                      anteriores. É sinal, não ruído: 97% seguem abaixo da metade no mês seguinte.
- **Atenção (queda moderada)**      : TPV cartão caiu 30–60% (39% voltam sozinhas → fator menor).
- **Reativar cartão (voltou pro Pix)**: já usou o Tap e voltou a só receber Pix — resgatar (conhece o produto).
- **Reativar (parou de vez)**       : ativou cartão antes e está morta agora (cartão + Pix ~0).
                                      VAZIA NESTA BASE: toda conta que ativou segue recebendo Pix, então quem
                                      para o cartão cai em "Reativar cartão". Mantida para a base real.
- **Cross-sell Pix→Tap**            : recebe Pix e nunca passou cartão — oferecer a maquininha.
- **Ativar (nunca vendeu)**         : afiliou e nunca vendeu no cartão — entender o bloqueio.
- **Reprecificar (abaixo da curva)**: ativa, sem queda, paga taxa ≥0,30pp abaixo da mediana do segmento (Op E)
                                      e NÃO negociou taxa nos últimos 6 meses (quem ganhou desconto citando concorrente
                                      não é reajustado: recusa leva o TPV a ~37% do nível; o motivo avisa "não reajustar").
- **Oferecer D0**                   : ativa, sem queda, D1 e ≥60% do TPV no cartão (Op D0).
- **Proteger (saudável)**           : ativa, classe A/B e estável — manter relacionamento.
- **Acompanhar / Baixa prioridade** : resto.

valor_em_jogo_rs (receita líquida/mês):
- win-back / atenção     → receita perdida = nível dos 2 meses anteriores − último mês.
- reprecificar           → TPV cartão do último mês × metade do gap / 100 (mesma régua do slide 22b).
- oferecer D0            → TPV cartão do último mês × uplift D0−D1 (pp) / 100 (mesma régua do slide 19b).
- proteger / acompanhar  → receita líquida recente (média dos 2 últimos meses).
- cross-sell / reativar-cartão → pelo **tamanho do Pix**: Pix × (cartão/Pix típico de quem usa os dois no segmento)
                           × margem do segmento, limitado ao p90 da receita do segmento.
- ativar (M0, M1 ou depois) → mediana da receita dos ativos do **segmento** (P11); se já recebe Pix, pelo tamanho do Pix.
prioridade = valor_em_jogo × fator (probabilidade de a ação da semana mudar o resultado).
Win-back/Atenção trazem o **contexto** da queda: variação da conta típica do segmento (sazonal?), última negociação
(desconto recusado/aprovado e concorrente citado) e maquininha anterior.

Holdout: ~20% das contas acionáveis ficam como **controle** (sorteio fixo por hash do conta_id, estável
semana a semana). Não vão para o CSV do vendedor; ficam marcadas no consolidado para a leitura D+30.

Rodar: `python src/lista_semanal.py` (precisa do cubo; rode `python src/cube.py` antes).
Saídas: outputs/lista_semanal/<vendedor>.csv (+ sem_owner.csv) e outputs/tabelas/lista_semanal.csv (tudo).
"""
from functools import lru_cache
from pathlib import Path
import hashlib
import re
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import q            # noqa: E402
from score import nota_mensal, consolidar  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT_LISTAS = ROOT / "outputs" / "lista_semanal"
OUT_TAB = ROOT / "outputs" / "tabelas"
POR_SITUACAO = 6      # top contas de CADA situação por vendedor (lista balanceada)
QUEDA_FORTE = 0.60    # queda do TPV cartão vs média dos 2 meses anteriores
QUEDA_MODERADA = 0.30
GAP_REPRECO = 0.30    # pp abaixo da mediana do segmento (= GAP_MIN do slide 22b)
MIX_D0 = 0.60         # % do TPV no cartão no período (= corte do slide 19b)
HOLDOUT_PCT = 20
HOLDOUT_SAL = "fala-tap-holdout-v1"   # trocar o sal = novo sorteio (só ao iniciar novo ciclo de medição)
JANELA_NEG = 6        # meses: quem negociou taxa nesse período NÃO entra em Reprecificar (recusa → TPV cai a 37%)
VAR_SAZONAL = -0.15   # se a conta típica do segmento caiu mais que isso, a queda pode ser sazonal
BASE_XLSX = ROOT / "data" / "base_case_sales_ops.xlsx"
MESES_PT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
SEM_MAQ = {"Nenhuma", "Não informado"}

WIN, QUEDA, REAT_PIX, REAT, CROSS, ATIV, REPRECO, D0, PROT, ACOMP, BAIXA = (
    "Win-back (queda forte)", "Atenção (queda moderada)", "Reativar cartão (voltou pro Pix)",
    "Reativar (parou de vez)", "Cross-sell Pix→Tap", "Ativar (nunca vendeu)",
    "Reprecificar (abaixo da curva)", "Oferecer D0", "Proteger (saudável)", "Acompanhar", "Baixa prioridade")
ATIV_M0, ATIV_M1 = "Ativar no M0 (janela de ativação)", "Ativar no M1 (última chamada)"

ORDEM = {s: i for i, s in enumerate([ATIV_M0, ATIV_M1, WIN, QUEDA, REAT_PIX, REAT, CROSS, ATIV, REPRECO, D0,
                                     PROT, ACOMP, BAIXA])}
FATOR = {ATIV_M0: 0.6, ATIV_M1: 0.5, WIN: 1.0, QUEDA: 0.4, REAT_PIX: 0.6, REAT: 0.5, CROSS: 0.5, ATIV: 0.3,
         REPRECO: 0.65, D0: 0.65, PROT: 0.15, ACOMP: 0.2, BAIXA: 0.1}
ACAO = {ATIV_M0: "Jota no WhatsApp: guiar a 1ª venda no cartão",
        ATIV_M1: "Quem trouxe a venda: ir até o cliente e fazer a 1ª venda junto",
        WIN: "Ligar esta semana: entender a queda", QUEDA: "Contato leve: checar se é sazonal",
        REAT_PIX: "Reativar o Tap (já conhece)", REAT: "Reativar / resgatar",
        CROSS: "Oferecer o Tap (maquininha)", ATIV: "Ativar / entender bloqueio",
        REPRECO: "Propor reajuste de meio gap", D0: "Oferecer recebimento D0",
        PROT: "Relacionamento / fidelizar", ACOMP: "Acompanhar", BAIXA: "—"}
OPORTUNIDADE = {REAT_PIX, CROSS, ATIV, ATIV_M0, ATIV_M1}   # valor em jogo = potencial (mediana do segmento)


def _situacao(r) -> str:
    if r.ativou == 0 and r.idade in (0, 1):      # nunca vendeu no cartão e ainda está na janela (M0) ou logo depois
        return ATIV_M0 if r.idade == 0 else ATIV_M1
    if r.so_pix_fim == 1:
        return REAT_PIX if r.ativou == 1 else CROSS
    if r.base_ativa_fim == 0:
        return REAT if r.ativou == 1 else ATIV
    if r.ativo_fim == 1:
        if r.queda >= QUEDA_FORTE:
            return WIN
        if r.queda >= QUEDA_MODERADA:
            return QUEDA
        if r.gap_taxa >= GAP_REPRECO and not r.negociou_recente:
            return REPRECO
        if r.liq_fim == "D1" and r.mix_periodo >= MIX_D0:
            return D0
        return PROT if r.classe_recente in ("A", "B") else ACOMP
    return BAIXA


def _rs(v: float) -> str:
    """R$ no formato brasileiro, sem centavos (R$ 133.792)."""
    return f"R$ {v:,.0f}".replace(",", ".")


def _pct(v: float, casas: int = 2) -> str:
    return f"{v:.{casas}f}".replace(".", ",")


def nome_mes(m) -> str:
    m = int(m)
    return f"{MESES_PT[m % 100 - 1]}/{str(m // 100)[2:]}"


def _mes_menos(m: int, k: int) -> int:
    a, mm = divmod(int(m), 100)
    idx = a * 12 + mm - 1 - k
    return (idx // 12) * 100 + idx % 12 + 1


@lru_cache(maxsize=1)
def _negociacoes() -> pd.DataFrame:
    n = pd.read_excel(BASE_XLSX, sheet_name="negociacoes")
    n["mes"] = n["mes_pedido"].astype(str).str[:7].str.replace("-", "").astype(int)
    return n


def _contexto_queda(r) -> str:
    """O porquê provável da queda, com o que a base sabe: sazonal? negociação? maquininha de antes?"""
    partes = []
    if pd.notna(r.var_seg):
        if r.var_seg > VAR_SAZONAL:
            partes.append(f"no segmento, a conta típica variou {r.var_seg:+.0%} → não parece sazonal")
        else:
            partes.append(f"o segmento também caiu ({r.var_seg:+.0%}) → pode ser sazonal")
    if r.neg_decisao == "recusada":
        partes.append(f"teve desconto recusado em {nome_mes(r.neg_mes)} (citou {r.neg_concorrente})")
    elif r.neg_decisao == "aprovada":
        partes.append(f"ganhou desconto em {nome_mes(r.neg_mes)} (citou {r.neg_concorrente})")
    if isinstance(r.maq_anterior, str) and r.maq_anterior not in SEM_MAQ:
        partes.append(f"usava {r.maq_anterior} antes")
    return (" Contexto: " + "; ".join(partes) + ".") if partes else ""


def _motivo(r) -> str:
    txt = _motivo_base(r)
    if r.situacao in (WIN, QUEDA):
        # o score mede VALOR (classe no histórico), não a queda: ele satura nas contas grandes (régua v/(v+mediana)),
        # então a queda vem do TPV e o score diz quanto a conta vale para o contato
        if r.classe_medio in ("A", "B"):
            txt += f" Pelo score é conta classe {r.classe_medio} (nota {r.score_acum_medio:.0f} no histórico): vale a ligação."
        else:
            txt += f" Pelo score é conta classe {r.classe_medio} (nota {r.score_acum_medio:.0f}): de menor valor."
        txt += _contexto_queda(r)
    if r.gap_taxa >= GAP_REPRECO and r.negociou_recente and r.ativo_fim == 1:
        txt += (f" Taxa {_pct(r.gap_taxa)}pp abaixo da curva, mas negociou em {nome_mes(r.neg_mes)} "
                f"(citou {r.neg_concorrente}): não reajustar agora.")
    if r.flag_cross_sell and r.ativo_fim == 1:   # ativa, mas o Pix supera o cartão: espaço de cross-sell
        txt += f" Recebe mais por Pix ({_rs(r.pix_recente)}/mês) do que passa no Tap: oferecer o cartão."
    return txt


def _motivo_base(r) -> str:
    v = r.valor_em_jogo_rs
    if r.situacao in (WIN, QUEDA):
        return (f"TPV cartão caiu {r.queda:.0%} ({_rs(r.t_ref)} → {_rs(r.t_fim)}/mês); "
                f"~{_rs(v)}/mês de receita perdida.")
    if r.situacao == REAT_PIX:
        return f"Usava o cartão e voltou a só receber Pix ({_rs(r.pix_fim)}/mês); reativar o Tap (~{_rs(v)}/mês)."
    if r.situacao == REAT:
        return f"Parou de transacionar no cartão; vinha de ~{_rs(v)}/mês."
    if r.situacao == CROSS:
        return (f"Recebe {_rs(r.pix_fim)} de Pix/mês e nunca passou cartão; se o cartão dele vier para o Tap, "
                f"~{_rs(v)}/mês (estimado pelo tamanho do Pix).")
    if r.situacao == ATIV_M0:
        return (f"Abriu a conta em {nome_mes(r.safra)} e ainda não vendeu no cartão. Na base, só ~3% de quem não ativa "
                f"no 1º mês ativa depois: a janela é agora (~{_rs(v)}/mês).")
    if r.situacao == ATIV_M1:
        return (f"Abriu em {nome_mes(r.safra)} e passou o 1º mês sem vender no cartão: última chamada, agora com quem "
                f"trouxe a venda (~{_rs(v)}/mês).")
    if r.situacao == ATIV:
        return f"Afiliou e nunca vendeu no cartão; potencial ~{_rs(v)}/mês (mediana do segmento)."
    if r.situacao == REPRECO:
        return (f"Paga {_pct(r.taxa_fim)}%, {_pct(r.gap_taxa)}pp abaixo da mediana do segmento; "
                f"meio gap rende ~{_rs(v)}/mês.")
    if r.situacao == D0:
        return f"D1 com {r.mix_periodo:.0%} do TPV no cartão; migrar para D0 rende ~{_rs(v)}/mês."
    if r.situacao == PROT:
        return f"Conta saudável, classe {r.classe_recente}; ~{_rs(v)}/mês a preservar."
    return f"Ativa, score {r.score_acum_recente:.0f}; acompanhar."


def _holdout(conta_id: str) -> bool:
    h = int(hashlib.md5(f"{HOLDOUT_SAL}:{conta_id}".encode()).hexdigest(), 16)
    return h % 100 < HOLDOUT_PCT


def montar_lista(acc: pd.DataFrame | None = None) -> pd.DataFrame:
    """`acc` = score por conta já calculado (o agente pontua primeiro e passa aqui); sem ele, calcula na hora."""
    if acc is None:
        mensal, _, _ = nota_mensal()
        acc = consolidar(mensal)             # score por conta (+ segmento/canal/vendedor)
    mesf = int(q("SELECT MAX(CD_MES) m FROM cubo")["m"][0])

    est = q("""
        WITH ult AS (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY conta_id ORDER BY CD_MES DESC) rn FROM cubo)
        SELECT conta_id,
               MAX(ativou_alguma_vez::INT)                         ativou,
               MAX(CASE WHEN rn=1 THEN ativo_mes::INT END)         ativo_fim,
               MAX(CASE WHEN rn=1 THEN base_ativa::INT END)        base_ativa_fim,
               MAX(CASE WHEN rn=1 THEN ativa_so_pix::INT END)      so_pix_fim,
               MAX(CASE WHEN rn=1 THEN pix_recebido END)           pix_fim,
               MAX(CASE WHEN rn=1 THEN tpv_cartao END)             t_fim,
               MAX(CASE WHEN rn=1 THEN receita_liquida END)        r_fim,
               MAX(CASE WHEN rn=1 THEN taxa_vigente_pct END)       taxa_fim,
               MAX(CASE WHEN rn=1 THEN liquidacao END)             liq_fim,
               ANY_VALUE(maquininha_anterior)                      maq_anterior,
               MAX(CASE WHEN rn=1 THEN M_AFILIACAO END)            idade,      -- 0 = mês em que abriu a conta
               MIN(CD_SAFRA_AFILIACAO)                             safra,
               AVG(receita_liquida) FILTER (WHERE rn <= 2)         receita_recente,
               -- nível de referência: média dos 2 meses anteriores com cartão, fora do M0 de ativação
               AVG(tpv_cartao)      FILTER (WHERE rn IN (2,3) AND ativo_mes AND M_ATIVACAO >= 1) t_ref,
               AVG(receita_liquida) FILTER (WHERE rn IN (2,3) AND ativo_mes AND M_ATIVACAO >= 1) r_ref,
               SUM(tpv_cartao) / NULLIF(SUM(tpv_cartao + pix_recebido), 0) mix_periodo
        FROM ult GROUP BY conta_id""")
    seg = q(f"""SELECT segmento, median(receita_liquida) med_seg, median(taxa_vigente_pct) taxa_med_seg
                FROM cubo WHERE CD_MES={mesf} AND tpv_cartao>0 GROUP BY 1""")
    mg = q("""SELECT liquidacao, 100.0*SUM(receita_bruta_cartao-custo_cartao)/SUM(tpv_cartao) m
              FROM cubo WHERE tpv_cartao>0 GROUP BY 1""").set_index("liquidacao")["m"]
    uplift_pp = float(mg["D0"] - mg["D1"])
    # potencial do cross-sell pelo TAMANHO do Pix: Pix × (cartão/Pix típico de quem usa os dois) × margem do segmento
    pot = q(f"""SELECT segmento,
                    median(tpv_cartao / pix_recebido) FILTER (WHERE tpv_cartao > 0 AND pix_recebido > 0) razao_cp,
                    SUM(receita_liquida) FILTER (WHERE tpv_cartao > 0) / SUM(tpv_cartao) FILTER (WHERE tpv_cartao > 0) margem,
                    quantile_cont(receita_liquida, 0.9) FILTER (WHERE tpv_cartao > 0) teto
                FROM cubo WHERE CD_MES={mesf} GROUP BY 1""")

    # última negociação até o mês da lista (quem negociou há pouco não é reprecificado)
    neg = _negociacoes()
    neg = (neg[neg["mes"] <= mesf].sort_values("mes").groupby("conta_id").tail(1)
           [["conta_id", "mes", "decisao", "concorrente"]]
           .rename(columns={"mes": "neg_mes", "decisao": "neg_decisao", "concorrente": "neg_concorrente"}))

    df = (acc.merge(est, on="conta_id").merge(seg, on="segmento", how="left")
             .merge(pot, on="segmento", how="left").merge(neg, on="conta_id", how="left"))
    df["negociou_recente"] = df["neg_mes"].notna() & (df["neg_mes"] > _mes_menos(mesf, JANELA_NEG))
    df["queda"] = (1 - df["t_fim"] / df["t_ref"]).where(df["t_ref"] > 0).fillna(0.0)
    var = (df["t_fim"] / df["t_ref"] - 1).where(df["t_ref"] > 0)
    df["var_seg"] = df["segmento"].map(var.groupby(df["segmento"]).median())   # a conta típica do segmento
    df["gap_taxa"] = (df["taxa_med_seg"] - df["taxa_fim"]).fillna(0.0)
    df["mix_periodo"] = df["mix_periodo"].fillna(0.0)
    df["situacao"] = df.apply(_situacao, axis=1)

    s = df["situacao"]
    df["valor_em_jogo_rs"] = df["receita_recente"].clip(lower=0)
    caiu = s.isin([WIN, QUEDA])
    df.loc[caiu, "valor_em_jogo_rs"] = (df.loc[caiu, "r_ref"] - df.loc[caiu, "r_fim"]).clip(lower=0)
    df.loc[s == REPRECO, "valor_em_jogo_rs"] = df["t_fim"] * (df["gap_taxa"] / 2) / 100
    df.loc[s == D0, "valor_em_jogo_rs"] = df["t_fim"] * uplift_pp / 100
    oport = s.isin(OPORTUNIDADE)
    df.loc[oport, "valor_em_jogo_rs"] = df.loc[oport, "med_seg"].fillna(0)
    # quem já recebe Pix: potencial proporcional ao tamanho (não a mediana do segmento para todos)
    pelo_pix = (s.isin([CROSS, REAT_PIX]) | (s.isin([ATIV_M0, ATIV_M1]) & (df["pix_fim"].fillna(0) > 0))) \
        & df["razao_cp"].notna()
    est_pix = (df["pix_fim"].fillna(0) * df["razao_cp"] * df["margem"]).clip(upper=df["teto"])
    df.loc[pelo_pix, "valor_em_jogo_rs"] = est_pix[pelo_pix]
    df["valor_em_jogo_rs"] = df["valor_em_jogo_rs"].round(0)

    df["acao_sugerida"] = s.map(ACAO)
    # ativa e saudável, mas o Pix supera o cartão: a ação certa é o cross-sell, não só relacionamento
    cs_ativo = df["flag_cross_sell"] & (df["ativo_fim"] == 1) & s.isin([PROT, ACOMP])
    df.loc[cs_ativo, "acao_sugerida"] = "Oferecer o Tap para o Pix que ele recebe"
    df["prioridade"] = (df["valor_em_jogo_rs"] * s.map(FATOR)).round(0)
    df["pix_fim"] = df["pix_fim"].fillna(0)
    df["motivo"] = df.apply(_motivo, axis=1)
    df["grupo"] = df["conta_id"].map(lambda c: "holdout" if _holdout(c) else "acionar")
    df.loc[s == BAIXA, "grupo"] = "fora"
    df["ordem"] = s.map(ORDEM)
    df.attrs["uplift_pp"] = uplift_pp
    # agrupado por situação (urgência) e, dentro, por prioridade
    return df.sort_values(["ordem", "prioridade"], ascending=[True, False]).reset_index(drop=True)


def _slug(nome: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(nome).lower()).strip("_")


COLS = ["conta_id", "segmento", "canal", "situacao", "motivo", "acao_sugerida",
        "valor_em_jogo_rs", "prioridade", "score_acum_medio", "score_acum_recente",
        "classe_recente", "flag_cross_sell", "pix_recente", "vendedor", "grupo"]


def main():
    df = montar_lista()
    OUT_LISTAS.mkdir(parents=True, exist_ok=True)
    OUT_TAB.mkdir(parents=True, exist_ok=True)
    df[COLS].to_csv(OUT_TAB / "lista_semanal.csv", index=False, encoding="utf-8-sig")

    # uma lista por vendedor: só o grupo "acionar" (holdout fica de fora), top POR_SITUACAO
    # contas de CADA situação (lista balanceada), agrupada por urgência. + a dos "sem owner".
    acionaveis = df[df["grupo"] == "acionar"]
    for vend, g in acionaveis.groupby("vendedor"):
        nome = "sem_owner" if vend == "sem owner" else _slug(vend)
        lista = (g.groupby("situacao", sort=False).head(POR_SITUACAO)
                 .sort_values(["ordem", "prioridade"], ascending=[True, False]))
        lista[COLS].to_csv(OUT_LISTAS / f"{nome}.csv", index=False, encoding="utf-8-sig")

    print(f"uplift D0−D1: {df.attrs['uplift_pp']:.3f} pp do TPV cartão")
    print("=== contas por situação (valor em jogo somado, R$/mês) ===")
    resumo = df.pivot_table(index="situacao", columns="grupo", values="valor_em_jogo_rs",
                            aggfunc=["size", "sum"], fill_value=0)
    resumo.columns = [f"{'contas' if a == 'size' else 'valor'}_{b}" for a, b in resumo.columns]
    resumo["ordem"] = [ORDEM[s] for s in resumo.index]
    print(resumo.sort_values("ordem").drop(columns="ordem").round(0).to_string())
    print(f"\nholdout: {(df.grupo == 'holdout').sum()} de {(df.grupo != 'fora').sum()} contas acionáveis "
          f"({(df.grupo == 'holdout').mean() / (df.grupo != 'fora').mean():.1%})")
    print(f"arquivos: {OUT_LISTAS}\\<vendedor>.csv  +  {OUT_TAB / 'lista_semanal.csv'}")
    print("\n=== exemplo: lista do Vendedor A (top de cada situação) ===")
    va = (acionaveis[acionaveis["vendedor"] == "Vendedor A"]
          .groupby("situacao", sort=False).head(3)
          .sort_values(["ordem", "prioridade"], ascending=[True, False]))
    print(va[["conta_id", "situacao", "valor_em_jogo_rs", "prioridade", "acao_sugerida", "segmento"]].to_string(index=False))


if __name__ == "__main__":
    main()
