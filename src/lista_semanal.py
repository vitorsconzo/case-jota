"""Lista semanal de ação por vendedor — o que chega na segunda-feira.

A partir do **score de conta** (src/score.py) + o **estado atual** de cada conta (no cubo),
cada conta recebe uma **situação de ação**, com motivo legível, ação sugerida, valor em jogo
e prioridade. A lista de cada vendedor é **agrupada por situação** (da mais urgente para a
menos) e, dentro de cada grupo, ordenada por prioridade.

Situações (uma por conta):
- **Win-back (caindo)**            : ativa no cartão, mas o score recente caiu — ligar antes do churn.
- **Reativar cartão (voltou pro Pix)**: já usou o Tap e voltou a só receber Pix — resgatar (conhece o produto).
- **Reativar (parou de vez)**      : ativou cartão antes e está morta agora.
- **Cross-sell Pix→Tap**           : recebe Pix e nunca passou cartão — oferecer a maquininha.
- **Ativar (nunca vendeu)**        : afiliou e nunca vendeu no cartão — entender o bloqueio.
- **Proteger (saudável)**          : ativa, classe A/B e estável — manter relacionamento.
- **Acompanhar / Baixa prioridade**: resto.

valor_em_jogo_rs:
- contas que já faturam (win-back/reativar-de-vez/proteger/acompanhar) → receita líquida recente (média dos 2 últimos meses).
- oportunidades (cross-sell/ativar/reativar-cartão) → mediana da receita dos ativos do **segmento** (ex-outlier, P11).
prioridade = valor_em_jogo × fator (probabilidade de a ação da semana mudar o resultado).

Rodar: `python src/lista_semanal.py` (precisa do cubo; rode `python src/cube.py` antes).
Saídas: outputs/lista_semanal/<vendedor>.csv (+ sem_owner.csv) e outputs/tabelas/lista_semanal.csv (tudo).
"""
from pathlib import Path
import re
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import q            # noqa: E402
from score import nota_mensal, consolidar  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT_LISTAS = ROOT / "outputs" / "lista_semanal"
OUT_TAB = ROOT / "outputs" / "tabelas"
POR_SITUACAO = 6    # top contas de CADA situação por vendedor (lista balanceada)
GAP_WINBACK = 8     # queda (médio − recente) que marca "perdendo fôlego"

WIN, REAT_PIX, REAT, CROSS, ATIV, PROT, ACOMP, BAIXA = (
    "Win-back (caindo)", "Reativar cartão (voltou pro Pix)", "Reativar (parou de vez)",
    "Cross-sell Pix→Tap", "Ativar (nunca vendeu)", "Proteger (saudável)", "Acompanhar", "Baixa prioridade")

ORDEM = {WIN: 0, REAT_PIX: 1, REAT: 2, CROSS: 3, ATIV: 4, PROT: 5, ACOMP: 6, BAIXA: 7}
FATOR = {WIN: 1.0, REAT_PIX: 0.6, REAT: 0.5, CROSS: 0.5, ATIV: 0.3, PROT: 0.15, ACOMP: 0.2, BAIXA: 0.1}
ACAO = {WIN: "Ligar antes de virar churn", REAT_PIX: "Reativar o Tap (já conhece)",
        REAT: "Reativar / resgatar", CROSS: "Oferecer o Tap (maquininha)",
        ATIV: "Ativar / entender bloqueio", PROT: "Relacionamento / fidelizar",
        ACOMP: "Acompanhar", BAIXA: "—"}
OPORTUNIDADE = {REAT_PIX, CROSS, ATIV}   # valor em jogo = potencial (mediana do segmento)


def _situacao(r) -> str:
    if r.so_pix_fim == 1:
        return REAT_PIX if r.ativou == 1 else CROSS
    if r.base_ativa_fim == 0:
        return REAT if r.ativou == 1 else ATIV
    if r.ativo_fim == 1:
        if r.score_acum_recente < r.score_acum_medio - GAP_WINBACK:
            return WIN
        return PROT if r.classe_recente in ("A", "B") else ACOMP
    return BAIXA


def _motivo(r) -> str:
    v = r.valor_em_jogo_rs
    if r.situacao == WIN:
        return f"Era boa (score {r.score_acum_medio:.0f}) e caiu para {r.score_acum_recente:.0f}; ~R$ {v:.0f}/mês em risco."
    if r.situacao == REAT_PIX:
        return f"Usava o cartão e voltou a só receber Pix (R$ {r.pix_fim:.0f}/mês); reativar o Tap (~R$ {v:.0f}/mês)."
    if r.situacao == REAT:
        return f"Parou de transacionar no cartão; vinha de ~R$ {v:.0f}/mês."
    if r.situacao == CROSS:
        return f"Recebe R$ {r.pix_fim:.0f} de Pix/mês e nunca passou cartão; potencial ~R$ {v:.0f}/mês no Tap."
    if r.situacao == ATIV:
        return f"Afiliou e nunca vendeu no cartão; potencial ~R$ {v:.0f}/mês (mediana do segmento)."
    if r.situacao == PROT:
        return f"Conta saudável, classe {r.classe_recente}; ~R$ {v:.0f}/mês a preservar."
    return f"Ativa, score {r.score_acum_recente:.0f}; acompanhar."


def montar_lista() -> pd.DataFrame:
    mensal, _, _ = nota_mensal()
    acc = consolidar(mensal)                 # score por conta (+ segmento/canal/vendedor)
    mesf = int(q("SELECT MAX(CD_MES) m FROM cubo")["m"][0])

    est = q("""
        WITH ult AS (
            SELECT conta_id, CD_MES, ativo_mes, base_ativa, ativa_so_pix, pix_recebido, receita_liquida,
                   ativou_alguma_vez,
                   ROW_NUMBER() OVER (PARTITION BY conta_id ORDER BY CD_MES DESC) rn
            FROM cubo)
        SELECT conta_id,
               MAX(ativou_alguma_vez::INT)                    ativou,
               MAX(CASE WHEN rn=1 THEN ativo_mes::INT END)    ativo_fim,
               MAX(CASE WHEN rn=1 THEN base_ativa::INT END)   base_ativa_fim,
               MAX(CASE WHEN rn=1 THEN ativa_so_pix::INT END) so_pix_fim,
               MAX(CASE WHEN rn=1 THEN pix_recebido END)      pix_fim,
               AVG(receita_liquida) FILTER (WHERE rn <= 2)    receita_recente
        FROM ult GROUP BY conta_id""")
    med_seg = q(f"""SELECT segmento, median(receita_liquida) med_seg
                    FROM cubo WHERE CD_MES={mesf} AND tpv_cartao>0 GROUP BY 1""")

    df = acc.merge(est, on="conta_id").merge(med_seg, on="segmento", how="left")
    df["situacao"] = df.apply(_situacao, axis=1)

    oport = df["situacao"].isin(OPORTUNIDADE)
    df["valor_em_jogo_rs"] = df["receita_recente"].clip(lower=0).round(0)
    df.loc[oport, "valor_em_jogo_rs"] = df.loc[oport, "med_seg"].fillna(0).round(0)

    df["acao_sugerida"] = df["situacao"].map(ACAO)
    df["prioridade"] = (df["valor_em_jogo_rs"] * df["situacao"].map(FATOR)).round(0)
    df["pix_fim"] = df["pix_fim"].fillna(0)
    df["motivo"] = df.apply(_motivo, axis=1)
    df["ordem"] = df["situacao"].map(ORDEM)
    # agrupado por situação (urgência) e, dentro, por prioridade
    return df.sort_values(["ordem", "prioridade"], ascending=[True, False]).reset_index(drop=True)


def _slug(nome: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(nome).lower()).strip("_")


COLS = ["conta_id", "segmento", "canal", "situacao", "motivo", "acao_sugerida",
        "valor_em_jogo_rs", "prioridade", "score_acum_medio", "score_acum_recente",
        "classe_recente", "vendedor"]


def main():
    df = montar_lista()
    OUT_LISTAS.mkdir(parents=True, exist_ok=True)
    OUT_TAB.mkdir(parents=True, exist_ok=True)
    df[COLS].to_csv(OUT_TAB / "lista_semanal.csv", index=False, encoding="utf-8-sig")

    # uma lista por vendedor: top POR_SITUACAO contas de CADA situação (lista balanceada),
    # agrupada por urgência. + a dos "sem owner" (liderança distribui).
    acionaveis = df[df["situacao"] != BAIXA]
    for vend, g in acionaveis.groupby("vendedor"):
        nome = "sem_owner" if vend == "sem owner" else _slug(vend)
        lista = (g.groupby("situacao", sort=False).head(POR_SITUACAO)
                 .sort_values(["ordem", "prioridade"], ascending=[True, False]))
        lista[COLS].to_csv(OUT_LISTAS / f"{nome}.csv", index=False, encoding="utf-8-sig")

    print("=== contas por situação (valor em jogo somado) ===")
    resumo = df.groupby("situacao").agg(contas=("conta_id", "size"),
                                        valor_total=("valor_em_jogo_rs", "sum")).round(0)
    resumo["ordem"] = [ORDEM[s] for s in resumo.index]
    print(resumo.sort_values("ordem").drop(columns="ordem").to_string())
    print(f"\narquivos: {OUT_LISTAS}\\<vendedor>.csv  +  {OUT_TAB / 'lista_semanal.csv'}")
    print("\n=== exemplo: lista do Vendedor A (top de cada situação) ===")
    va = (acionaveis[acionaveis["vendedor"] == "Vendedor A"]
          .groupby("situacao", sort=False).head(3)
          .sort_values(["ordem", "prioridade"], ascending=[True, False]))
    print(va[["conta_id", "situacao", "valor_em_jogo_rs", "prioridade", "acao_sugerida", "segmento"]].to_string(index=False))


if __name__ == "__main__":
    main()
