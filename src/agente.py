"""Agente comercial do Fala Tap — o ciclo que roda sozinho, sem depender de ninguém.

A cada dado novo, o agente fecha o ciclo:

    PERCEBER → MEDIR (D+30) → APRENDER → DECIDIR → AGIR → LEMBRAR

1. **Perceber:** lê a base até o mês corrente (score + situação de cada conta, via `lista_semanal`) e
   detecta o que **mudou** desde o ciclo anterior (contas que entraram em queda forte, voltaram pro Pix...).
2. **Medir (D+30):** pega as ações do ciclo anterior e compara a receita das contas **acionadas** com a do
   **holdout** (controle sorteado, mesma situação). A diferença é o efeito da ação.
3. **Aprender:** com amostra suficiente e efeito estatisticamente claro (|z| ≥ 2), recalibra o **fator** de
   cada situação (a "chance de a ação mudar o resultado" que pondera a prioridade). Sem evidência, mantém o
   fator de partida e registra o porquê.
4. **Decidir:** prioridade = valor em jogo × fator aprendido; respeita a **capacidade** de cada vendedor e
   não repete a mesma conta na mesma situação no ciclo seguinte (cooldown).
5. **Agir:** escreve a mensagem de cada vendedor (formato WhatsApp) e o resumo da liderança na caixa de
   saída — alertas urgentes no topo. O holdout entra na seleção, mas **não** é enviado.
6. **Lembrar:** grava memória (ações, medições, fatores) e um **diário** em linguagem natural do que viu,
   mediu e decidiu.

Custo zero: roda em Python puro sobre o cubo (sem API paga). A camada de **redação** (`redigir_*`) é
determinística; é o ponto onde um LLM (local e gratuito, ou o do Jota em produção) entra para escrever
a mensagem e conversar com o vendedor — sem mudar a lógica de decisão, que fica auditável.

Rodar (precisa do cubo: `python src/cube.py`):
    python src/agente.py              # modo evento: roda só se chegou mês novo (o que o agendador chama)
    python src/agente.py --replay     # demonstração: zera a memória e roda o ciclo mês a mês (jun→set/26)
    python src/agente.py --mes 202608 # um ciclo num mês específico
Saídas em outputs/agente/: caixa_saida/<mes>/<vendedor>.md, lideranca.md, memoria.json, diario.md, acoes.csv

Limite honesto da demonstração: no replay as contas **não** foram de fato acionadas, então a medição
acionadas × holdout funciona como **teste A/A** (efeito esperado ≈ 0). Isso valida o sorteio; o efeito real
só aparece com ação de verdade.
"""
from pathlib import Path
import argparse
import json
import math
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import q, recortar          # noqa: E402
import lista_semanal as L           # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "agente"
MEM = OUT / "memoria.json"

CAPACIDADE = 20          # contatos por vendedor por ciclo (inclui o controle sorteado)
COOLDOWN = 1             # ciclos sem repetir a mesma conta na mesma situação
N_MIN_ACIONAR = 30       # amostra mínima (acumulada) para recalibrar um fator
N_MIN_HOLDOUT = 10
Z_MIN = 2.0              # efeito precisa ser ≥ 2 erros-padrão
URGENTE_RS = 150         # win-back com receita perdida ≥ R$ 150/mês vira alerta da liderança
SITUACOES_ACAO = [L.WIN, L.QUEDA, L.REAT_PIX, L.REAT, L.CROSS, L.ATIV, L.REPRECO, L.D0, L.PROT]
MARCA = {L.WIN: "🔴", L.QUEDA: "🟠", L.REAT_PIX: "🔁", L.REAT: "🔁", L.CROSS: "💳", L.ATIV: "🚀",
         L.REPRECO: "🏷️", L.D0: "⚡", L.PROT: "🛡️", L.ACOMP: "👀"}
MESES_PT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


# ------------------------------------------------------------------ utilidades
def rs(v: float) -> str:
    return f"R$ {v:,.0f}".replace(",", ".")


def nome_mes(m: int) -> str:
    return f"{MESES_PT[m % 100 - 1]}/{str(m // 100)[2:]}"


def mes_seguinte(m: int) -> int:
    a, mm = divmod(m, 100)
    return (a + 1) * 100 + 1 if mm == 12 else m + 1


def meses_da_base() -> list[int]:
    recortar()
    return sorted(int(m) for m in q("SELECT DISTINCT CD_MES FROM cubo")["CD_MES"])


# ------------------------------------------------------------------ memória
def memoria_nova() -> dict:
    return {"ultimo_mes": None, "fatores": dict(L.FATOR), "ultima_situacao": {},
            "acoes": [], "medicoes": [], "aprendizado": [], "ciclos": []}


def carregar() -> dict:
    if MEM.exists():
        return json.loads(MEM.read_text(encoding="utf-8"))
    return memoria_nova()


def salvar(mem: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    MEM.write_text(json.dumps(mem, ensure_ascii=False, indent=1), encoding="utf-8")


# ------------------------------------------------------------------ 1. perceber
def perceber(mes: int, mem: dict) -> tuple[pd.DataFrame, dict]:
    recortar(mes)
    df = L.montar_lista()
    antes = mem.get("ultima_situacao", {})
    df["situacao_antes"] = df["conta_id"].map(antes)
    mudou = df["situacao_antes"].notna() & (df["situacao"] != df["situacao_antes"])
    sinais = {
        "contas": len(df),
        "por_situacao": df["situacao"].value_counts().to_dict(),
        "novos_winback": int((mudou & (df["situacao"] == L.WIN)).sum()),
        "novos_volta_pix": int((mudou & (df["situacao"] == L.REAT_PIX)).sum()),
        "receita_em_risco": float(df.loc[df["situacao"].isin([L.WIN, L.QUEDA]), "valor_em_jogo_rs"].sum()),
    }
    return df, sinais


# ------------------------------------------------------------------ 2. medir (D+30)
def medir(mes: int, mem: dict) -> list[dict]:
    """Efeito das ações do ciclo anterior: Δ receita (mês atual − mês da ação), acionadas × holdout."""
    alvo = [a for a in mem["acoes"] if mes_seguinte(a["mes"]) == mes]
    if not alvo:
        return []
    acoes = pd.DataFrame(alvo)
    depois = q(f"SELECT conta_id, receita_liquida r_depois FROM cubo WHERE CD_MES = {mes}")
    acoes = acoes.merge(depois, on="conta_id", how="left").fillna({"r_depois": 0.0})
    acoes["delta"] = acoes["r_depois"] - acoes["r_antes"]
    res = []
    for sit, g in acoes.groupby("situacao"):
        a, h = g[g["grupo"] == "acionar"]["delta"], g[g["grupo"] == "holdout"]["delta"]
        res.append({"mes_acao": int(g["mes"].iloc[0]), "mes_medido": mes, "situacao": sit,
                    "n_a": int(len(a)), "soma_a": float(a.sum()), "soma2_a": float((a ** 2).sum()),
                    "n_h": int(len(h)), "soma_h": float(h.sum()), "soma2_h": float((h ** 2).sum()),
                    "valor_a": float(g.loc[g["grupo"] == "acionar", "valor"].sum())})
    return res


def _efeito(n_a, s_a, s2_a, n_h, s_h, s2_h):
    """Diferença de médias (acionadas − holdout) e erro-padrão (Welch)."""
    if n_a < 2 or n_h < 2:
        return None, None
    m_a, m_h = s_a / n_a, s_h / n_h
    v_a = max(s2_a / n_a - m_a ** 2, 0) * n_a / (n_a - 1)
    v_h = max(s2_h / n_h - m_h ** 2, 0) * n_h / (n_h - 1)
    return m_a - m_h, math.sqrt(v_a / n_a + v_h / n_h)


# ------------------------------------------------------------------ 3. aprender
def aprender(mem: dict, mes: int) -> list[dict]:
    """Junta todas as medições por situação e recalibra o fator só com evidência."""
    if not mem["medicoes"]:
        return []
    med = pd.DataFrame(mem["medicoes"])
    decisoes = []
    for sit, g in med.groupby("situacao"):
        tot = g[["n_a", "soma_a", "soma2_a", "n_h", "soma_h", "soma2_h", "valor_a"]].sum()
        ef, se = _efeito(tot.n_a, tot.soma_a, tot.soma2_a, tot.n_h, tot.soma_h, tot.soma2_h)
        fator = mem["fatores"].get(sit, L.FATOR.get(sit, 0.1))
        d = {"mes": mes, "situacao": sit, "n_a": int(tot.n_a), "n_h": int(tot.n_h), "fator_antes": fator,
             "efeito": None if ef is None else round(ef, 1), "erro": None if se is None else round(se, 1)}
        if tot.n_a < N_MIN_ACIONAR or tot.n_h < N_MIN_HOLDOUT or ef is None:
            d.update(fator_novo=fator, decisao="amostra insuficiente — mantém o fator de partida")
        elif se == 0 or abs(ef / se) < Z_MIN:
            d.update(fator_novo=fator, decisao="sem efeito detectável (|z| < 2) — mantém o fator")
        else:
            captura = ef / (tot.valor_a / tot.n_a) if tot.valor_a > 0 else 0.0
            novo = round(0.5 * fator + 0.5 * min(max(captura, 0.05), 1.0), 2)
            mem["fatores"][sit] = novo
            d.update(fator_novo=novo, decisao=f"efeito real (z = {ef / se:.1f}) — recalibra pela captura observada")
        decisoes.append(d)
    return decisoes


# ------------------------------------------------------------------ 4. decidir
def decidir(df: pd.DataFrame, mem: dict, mes: int) -> pd.DataFrame:
    fat = mem["fatores"]
    df = df.copy()
    df["prioridade"] = (df["valor_em_jogo_rs"] * df["situacao"].map(fat).fillna(0.1)).round(0)
    elegiveis = df[df["situacao"].isin(SITUACOES_ACAO) & (df["grupo"] != "fora")]
    # cooldown: não repetir a mesma conta na mesma situação logo em seguida
    recentes = {(a["conta_id"], a["situacao"]) for a in mem["acoes"] if a["mes"] >= mes_menos(mes, COOLDOWN)}
    elegiveis = elegiveis[[(c, s) not in recentes for c, s in zip(elegiveis["conta_id"], elegiveis["situacao"])]]
    escolhidas = []
    for _, g in elegiveis.groupby("vendedor"):
        g = (g.sort_values("prioridade", ascending=False)
              .groupby("situacao", sort=False).head(L.POR_SITUACAO)       # lista balanceada
              .sort_values("prioridade", ascending=False).head(CAPACIDADE))
        escolhidas.append(g)
    sel = pd.concat(escolhidas) if escolhidas else elegiveis.head(0)
    return sel.sort_values(["vendedor", "ordem", "prioridade"], ascending=[True, True, False])


def mes_menos(m: int, k: int) -> int:
    for _ in range(k):
        a, mm = divmod(m, 100)
        m = (a - 1) * 100 + 12 if mm == 1 else m - 1
    return m


# ------------------------------------------------------------------ 5. agir (redação + caixa de saída)
def redigir_vendedor(vendedor: str, g: pd.DataFrame, mes: int) -> str:
    """Mensagem da segunda-feira para o vendedor (formato WhatsApp). Ponto de troca por um LLM."""
    linhas = [f"*Fala Tap · sua lista da semana — {vendedor}*",
              f"_base até {nome_mes(mes)} · {len(g)} contas · {rs(g['valor_em_jogo_rs'].sum())}/mês em jogo_", ""]
    for sit, gs in g.groupby("situacao", sort=False):
        linhas.append(f"{MARCA.get(sit, '•')} *{sit}* ({len(gs)})")
        for i, r in enumerate(gs.itertuples(), 1):
            linhas.append(f"{i}. {r.conta_id} · {r.segmento} — {r.motivo}")
            linhas.append(f"   → {r.acao_sugerida}")
        linhas.append("")
    linhas += ["Responda cada conta com ✅ resolvido · ⏳ em andamento · ❌ sem retorno.",
               "Em 30 dias eu comparo estas contas com um grupo de controle e conto o que funcionou."]
    return "\n".join(linhas) + "\n"


def redigir_lideranca(mes: int, sinais: dict, sel: pd.DataFrame, df: pd.DataFrame,
                      medicoes: list[dict], decisoes: list[dict], mem: dict) -> str:
    env = sel[sel["grupo"] == "acionar"]
    ctl = sel[sel["grupo"] == "holdout"]
    urg = env[(env["situacao"] == L.WIN) & (env["valor_em_jogo_rs"] >= URGENTE_RS)]
    linhas = [f"*Fala Tap · resumo do agente — {nome_mes(mes)}*", ""]
    linhas.append("*1. O que mudou*")
    linhas.append(f"- {sinais['novos_winback']} contas **entraram** em queda forte no cartão e "
                  f"{sinais['novos_volta_pix']} voltaram a só receber Pix desde o último ciclo.")
    linhas.append(f"- Receita em risco (quedas forte e moderada): **{rs(sinais['receita_em_risco'])}/mês**.")
    linhas.append("")
    linhas.append(f"*2. Alertas urgentes* ({len(urg)} win-back com ≥ {rs(URGENTE_RS)}/mês perdidos)")
    for r in urg.head(8).itertuples():
        linhas.append(f"- {r.conta_id} · {r.segmento} · {r.vendedor}: {r.motivo}")
    if urg.empty:
        linhas.append("- nenhum neste ciclo.")
    linhas.append("")
    linhas.append(f"*3. O que foi para a rua* — {len(env)} contatos enviados "
                  f"({rs(env['valor_em_jogo_rs'].sum())}/mês em jogo) · {len(ctl)} no controle (não enviados)")
    por_sit = env.groupby("situacao", sort=False).agg(contas=("conta_id", "size"), valor=("valor_em_jogo_rs", "sum"))
    for sit, r in por_sit.iterrows():
        linhas.append(f"- {sit}: {int(r.contas)} contas · {rs(r.valor)}/mês")
    so = df[(df["vendedor"] == "sem owner") & (df["grupo"] == "acionar") & df["situacao"].isin(SITUACOES_ACAO)]
    linhas.append(f"- **Sem owner:** {len(so)} contas acionáveis ({rs(so['valor_em_jogo_rs'].sum())}/mês) "
                  "aguardando distribuição — lista em `sem_owner.md`.")
    linhas.append("")
    linhas.append("*4. Funcionou? (D+30 do ciclo anterior: acionadas × controle)*")
    if not medicoes:
        linhas.append("- primeiro ciclo: nada a medir ainda.")
    for m in medicoes:
        ef, se = _efeito(m["n_a"], m["soma_a"], m["soma2_a"], m["n_h"], m["soma_h"], m["soma2_h"])
        txt = "amostra pequena" if ef is None else f"Δ receita acionadas − controle = {rs(ef)} ± {rs(2 * se)}"
        linhas.append(f"- {m['situacao']} (n = {m['n_a']} × {m['n_h']}): {txt}")
    linhas.append("")
    linhas.append(f"*5. O que o agente aprendeu* (recalibra com ≥ {N_MIN_ACIONAR} acionadas × "
                  f"{N_MIN_HOLDOUT} de controle acumuladas e |z| ≥ {Z_MIN:.0f})")
    if not decisoes:
        linhas.append("- fatores de partida (sem medição ainda).")
    for d in decisoes:
        linhas.append(f"- {d['situacao']}: fator {d['fator_antes']} → {d['fator_novo']} ({d['decisao']}).")
    return "\n".join(linhas) + "\n"


def agir(mes: int, sel: pd.DataFrame, texto_lideranca: str) -> Path:
    pasta = OUT / "caixa_saida" / str(mes)
    pasta.mkdir(parents=True, exist_ok=True)
    for f in pasta.glob("*.md"):
        f.unlink()
    env = sel[sel["grupo"] == "acionar"]
    for vend, g in env.groupby("vendedor"):
        nome = "sem_owner" if vend == "sem owner" else L._slug(vend)
        (pasta / f"{nome}.md").write_text(redigir_vendedor(vend, g, mes), encoding="utf-8")
    (pasta / "lideranca.md").write_text(texto_lideranca, encoding="utf-8")
    return pasta


# ------------------------------------------------------------------ 6. lembrar + ciclo
def registrar_acoes(mem: dict, sel: pd.DataFrame, mes: int) -> None:
    for r in sel.itertuples():
        mem["acoes"].append({"mes": mes, "conta_id": r.conta_id, "situacao": r.situacao, "grupo": r.grupo,
                             "vendedor": r.vendedor, "valor": float(r.valor_em_jogo_rs),
                             "r_antes": float(r.r_fim) if pd.notna(r.r_fim) else 0.0})


def escrever_diario(mes: int, sinais: dict, sel: pd.DataFrame, medicoes: list[dict], decisoes: list[dict]) -> str:
    env = sel[sel["grupo"] == "acionar"]
    partes = [f"## Ciclo {nome_mes(mes)}",
              f"**Vi:** {sinais['contas']} contas; {sinais['novos_winback']} novas quedas fortes, "
              f"{sinais['novos_volta_pix']} voltas ao Pix; {rs(sinais['receita_em_risco'])}/mês em risco."]
    if medicoes:
        n_a, n_h = sum(m["n_a"] for m in medicoes), sum(m["n_h"] for m in medicoes)
        partes.append(f"**Medi:** {n_a} contas acionadas × {n_h} de controle do ciclo anterior.")
    mud = [d for d in decisoes if d["fator_novo"] != d["fator_antes"]]
    if decisoes:
        partes.append("**Aprendi:** " + (", ".join(f"{d['situacao']} {d['fator_antes']}→{d['fator_novo']}" for d in mud)
                                         if mud else "nenhum fator mudou — sem efeito detectável ainda (mantive os de partida)."))
    partes.append(f"**Fiz:** {len(env)} contatos para {env['vendedor'].nunique()} carteiras "
                  f"({rs(env['valor_em_jogo_rs'].sum())}/mês em jogo); {int((sel['grupo'] == 'holdout').sum())} no controle.")
    return "\n\n".join(partes) + "\n"


def ciclo(mes: int, mem: dict) -> dict:
    df, sinais = perceber(mes, mem)
    medicoes = medir(mes, mem)
    mem["medicoes"].extend(medicoes)
    decisoes = aprender(mem, mes)
    mem["aprendizado"].extend(decisoes)
    sel = decidir(df, mem, mes)
    texto = redigir_lideranca(mes, sinais, sel, df, medicoes, decisoes, mem)
    pasta = agir(mes, sel, texto)
    registrar_acoes(mem, sel, mes)
    mem["ultima_situacao"] = dict(zip(df["conta_id"], df["situacao"]))
    mem["ultimo_mes"] = mes
    diario = escrever_diario(mes, sinais, sel, medicoes, decisoes)
    mem["ciclos"].append({"mes": mes, "enviados": int((sel["grupo"] == "acionar").sum()),
                          "controle": int((sel["grupo"] == "holdout").sum()),
                          "valor_enviado": float(sel.loc[sel["grupo"] == "acionar", "valor_em_jogo_rs"].sum()),
                          "novos_winback": sinais["novos_winback"]})
    with open(OUT / "diario.md", "a", encoding="utf-8") as f:
        f.write(diario + "\n")
    pd.DataFrame(mem["acoes"]).to_csv(OUT / "acoes.csv", index=False, encoding="utf-8-sig")
    salvar(mem)
    print(diario)
    print(f"caixa de saída: {pasta}\n")
    return mem


def main():
    ap = argparse.ArgumentParser(description="Agente comercial do Fala Tap")
    ap.add_argument("--replay", action="store_true", help="zera a memória e roda mês a mês (demonstração)")
    ap.add_argument("--mes", type=int, help="roda um ciclo num mês específico (YYYYMM)")
    ap.add_argument("--desde", type=int, default=202606, help="1º mês do replay (precisa de 2 meses anteriores)")
    args = ap.parse_args()

    meses = meses_da_base()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.replay:
        mem = memoria_nova()
        (OUT / "diario.md").write_text("# Diário do agente (replay)\n\n", encoding="utf-8")
        for m in [m for m in meses if m >= args.desde]:
            mem = ciclo(m, mem)
    elif args.mes:
        ciclo(args.mes, carregar())
    else:  # modo evento: só age se chegou mês novo
        mem = carregar()
        novo = meses[-1]
        if mem["ultimo_mes"] is not None and novo <= mem["ultimo_mes"]:
            print(f"sem dado novo (último ciclo: {nome_mes(mem['ultimo_mes'])}). Nada a fazer.")
            return
        if not (OUT / "diario.md").exists():
            (OUT / "diario.md").write_text("# Diário do agente\n\n", encoding="utf-8")
        ciclo(novo, mem)
    recortar()
    print("fatores atuais:", {k: v for k, v in carregar()["fatores"].items() if k in SITUACOES_ACAO})


if __name__ == "__main__":
    main()
