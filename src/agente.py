"""Agente comercial do Fala Tap — o ciclo que roda sozinho, sem depender de ninguém.

A cada dado novo, o agente fecha o ciclo:

    PONTUAR → PERCEBER → MEDIR (D+30) → APRENDER → DECIDIR → AGIR → LEMBRAR

0. **Pontuar (o produto vem primeiro):** lê a base até o mês corrente (sem olhar o futuro) e calcula o **score** de
   cada conta (`src/score.py`: nota mensal → acumulado histórico e recente → classe A/B/C/D + flag de cross-sell).
   Grava `score_contas.csv` na caixa de saída e compara a classe com a do ciclo anterior (quem subiu, quem caiu).
   Tudo o que vem depois usa esse score.
1. **Perceber:** com o score pronto, monta a situação de cada conta (via `lista_semanal`) e detecta o que **mudou**
   desde o ciclo anterior (contas que entraram em queda forte, voltaram pro Pix...).
2. **Medir (D+30):** compara a receita das contas **acionadas** no ciclo anterior com a do **controle** sorteado
   (mesma situação, mesmo canal). A diferença é o efeito da ação.
3. **Aprender:** com amostra suficiente e efeito claro (|z| ≥ 2), recalibra o **fator** de cada situação (a
   "chance de a ação do vendedor mudar o resultado"). Sem evidência, mantém o fator de partida e registra o porquê.
4. **Decidir — quem fala com quem:** valor em jogo × fator decide a ORDEM; o **score** (`src/score.py`, recalculado a
   cada ciclo sem olhar o futuro) decide o CANAL — classe A/B no histórico vai para o vendedor, C/D para o Jota.
   - **Ativação primeiro (a janela é o M0):** na base, só ~3% de quem não ativa no mês em que abre a conta ativa depois. Conta nova
     sem cartão → o **Jota** guia a 1ª venda no WhatsApp; passou o M0 sem ativar → vai para **quem trouxe a venda**
     (vendedor: entra na lista dele sem disputar capacidade; parceiro: no resumo dele; Ads/indicação: segue com o Jota).
   - **Vendedor (topo):** até `CAPACIDADE` contas por carteira, onde o contato humano muda o resultado
     (prioridade = valor em jogo × fator; lista balanceada; sem repetir a conta no ciclo seguinte).
   - **Agente direto (cauda):** o resto das contas acionáveis em situações que uma mensagem resolve (cross-sell,
     ativação, reativar cartão, oferecer D0) — o agente fala com o **comerciante** pelo WhatsApp do Jota.
   - **Controle:** ~20% sorteado não recebe nada (nem do vendedor, nem do agente), para medir o efeito.
5. **Agir — o que sai (pasta `outputs/agente/caixa_saida/<mes>/`):**
   - `<vendedor>_diario.md`  : **resumo diário** da carteira por situação (% e ▲▼ desde o último) + até 3 novidades;
   - `<vendedor>_semana.md`  : **lista da semana** por cliente (só o topo, com motivo e ação);
   - `<vendedor>_carteira.csv`: a carteira inteira ordenada por prioridade (planilha anexa à mensagem da semana);
   - `agente_direto.csv` + `agente_direto.md`: as mensagens que o agente manda direto aos comerciantes;
   - `parceiro_<codigo>.md`: **resumo mensal ao parceiro** (indicados, % no cartão, remuneração e quem ainda não
     vende no cartão — o parceiro ajuda a ativar e, no rebate/overpricing, ganha junto);
   - `lideranca.md`: o que mudou, alertas (win-back grande, parceiro que não ativa, conta grande sem dono), o que
     foi feito e se funcionou — em linguagem de negócio.
6. **Lembrar:** memória (ações, medições, fatores, último resumo) e um **diário** técnico do que viu, mediu e decidiu.

Custo zero: Python puro sobre o cubo (sem API paga). A camada de **redação** (`redigir_*`) é determinística; é o
ponto onde um LLM (local e gratuito, ou o do Jota em produção) entra para escrever e conversar — sem mudar a lógica
de decisão, que fica auditável.

Rodar (precisa do cubo: `python src/cube.py`):
    python src/agente.py              # modo evento: roda só se chegou mês novo (o que o agendador chama)
    python src/agente.py --replay     # demonstração: zera a memória e roda o ciclo mês a mês (jun→set/26)
    python src/agente.py --mes 202608 # um ciclo num mês específico

Limites honestos: (i) a base do case é **mensal**, então no replay o "diário" sai uma vez por ciclo — em produção
roda a cada TPV diário; (ii) no replay ninguém foi de fato acionado, então acionadas × controle é um **teste A/A**
(efeito esperado ≈ 0, valida o sorteio). O efeito real só aparece com ação de verdade.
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
from score import nota_mensal, consolidar  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "agente"
MEM = OUT / "memoria.json"

CAPACIDADE = 20          # contas por vendedor por semana (inclui o controle sorteado)
COOLDOWN = 1             # ciclos sem repetir a mesma conta na mesma situação
N_MIN_ACIONAR = 30       # amostra mínima (acumulada) para recalibrar um fator
N_MIN_HOLDOUT = 10
Z_MIN = 2.0              # efeito precisa ser ≥ 2 erros-padrão
URGENTE_RS = 150         # win-back com receita perdida ≥ R$ 150/mês vira alerta da liderança
CONTA_GRANDE_RS = 760    # receita recente ≥ p90 das contas ativas → "conta grande"
PARCEIRO_MIN_CONTAS = 20 # alerta de parceiro: ≥ 20 afiliados nos 3 meses anteriores...
PARCEIRO_MAX_ATIV = 0.40 # ...e ativação abaixo de 40%
NOVIDADES_DIA = 3

SITUACOES_ACAO = [L.ATIV_M0, L.ATIV_M1, L.WIN, L.QUEDA, L.REAT_PIX, L.REAT, L.CROSS, L.ATIV, L.REPRECO, L.D0, L.PROT]
CAUDA = {L.CROSS, L.ATIV, L.REAT_PIX, L.D0}                 # uma mensagem do agente resolve
CLASSES_VENDEDOR = {"A", "B"}                               # score: classes que vão para o contato humano
NOVIDADE = {L.WIN: "ligar hoje", L.QUEDA: "checar esta semana", L.REAT_PIX: "voltou a só receber Pix"}
MARCA = {L.ATIV_M0: "🆕", L.ATIV_M1: "🎯", L.WIN: "🔴", L.QUEDA: "🟠", L.REAT_PIX: "🔁", L.REAT: "🔁", L.CROSS: "💳",
         L.ATIV: "🚀", L.REPRECO: "🏷️", L.D0: "⚡", L.PROT: "🛡️", L.ACOMP: "👀", L.BAIXA: "·"}
CURTO = {L.ATIV_M0: "Ativar no M0", L.ATIV_M1: "Ativar no M1",
         L.WIN: "Win-back", L.QUEDA: "Atenção", L.REAT_PIX: "Reativar cartão", L.REAT: "Reativar",
         L.CROSS: "Cross-sell", L.ATIV: "Ativar", L.REPRECO: "Reprecificar", L.D0: "D0",
         L.PROT: "Proteger", L.ACOMP: "Acompanhar", L.BAIXA: "Baixa"}
nome_mes = L.nome_mes


# ------------------------------------------------------------------ utilidades
def rs(v: float) -> str:
    return f"R$ {v:,.0f}".replace(",", ".")


def contas(n: int) -> str:
    return f"{n} conta" if n == 1 else f"{n} contas"


def mes_seguinte(m: int) -> int:
    a, mm = divmod(m, 100)
    return (a + 1) * 100 + 1 if mm == 12 else m + 1


def slug(vend: str) -> str:
    return "sem_owner" if vend == "sem owner" else L._slug(vend)


def meses_da_base() -> list[int]:
    recortar()
    return sorted(int(m) for m in q("SELECT DISTINCT CD_MES FROM cubo")["CD_MES"])


# ------------------------------------------------------------------ memória
def memoria_nova() -> dict:
    return {"ultimo_mes": None, "fatores": dict(L.FATOR), "ultima_situacao": {}, "ultima_classe": {},
            "ultimo_resumo": {}, "acoes": [], "medicoes": [], "aprendizado": [], "ciclos": []}


def carregar() -> dict:
    if MEM.exists():
        mem = json.loads(MEM.read_text(encoding="utf-8"))
        mem.setdefault("ultimo_resumo", {})
        mem.setdefault("ultima_classe", {})
        return mem
    return memoria_nova()


def salvar(mem: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    MEM.write_text(json.dumps(mem, ensure_ascii=False, indent=1), encoding="utf-8")


# ------------------------------------------------------------------ 0. pontuar (o score vem primeiro)
VALOR_CLASSE = {"A": 3, "B": 2, "C": 1, "D": 0}


def pontuar(mes: int, mem: dict) -> tuple[pd.DataFrame, dict]:
    """Calcula o score de cada conta só com dados até `mes` e compara a classe com a do ciclo anterior."""
    recortar(mes)
    mensal, _, _ = nota_mensal()
    acc = consolidar(mensal)
    antes = acc["conta_id"].map(mem.get("ultima_classe", {}))
    agora = acc["classe_recente"].astype(str)
    tem = antes.notna()
    v_agora, v_antes = agora.map(VALOR_CLASSE).astype(float), antes.map(VALOR_CLASSE).astype(float)
    subiu = tem & (v_agora > v_antes)
    caiu = tem & (v_agora < v_antes)
    sinais = {"classes": {k: int(v) for k, v in agora.value_counts().reindex(list("ABCD"), fill_value=0).items()},
              "subiram_classe": int(subiu.sum()), "cairam_classe": int(caiu.sum()),
              "cairam_de_ab": int((caiu & antes.isin(["A", "B"])).sum())}
    return acc, sinais


# ------------------------------------------------------------------ 1. perceber
def perceber(mes: int, mem: dict, acc: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Com o score pronto, monta a situação de cada conta e vê o que mudou desde o ciclo anterior."""
    df = L.montar_lista(acc)
    df["situacao_antes"] = df["conta_id"].map(mem.get("ultima_situacao", {}))
    df["novidade"] = df["situacao_antes"].notna() & (df["situacao"] != df["situacao_antes"]) \
        & df["situacao"].isin(NOVIDADE)
    sinais = {
        "contas": len(df),
        "novos_winback": int((df["novidade"] & (df["situacao"] == L.WIN)).sum()),
        "novos_volta_pix": int((df["novidade"] & (df["situacao"] == L.REAT_PIX)).sum()),
        "receita_em_risco": float(df.loc[df["situacao"].isin([L.WIN, L.QUEDA]), "valor_em_jogo_rs"].sum()),
        "parceiros": alerta_parceiros(mes),
    }
    return df, sinais


def alerta_parceiros(mes: int) -> list[dict]:
    """Parceiros que trazem cadastro e não ativação: safras dos 3 meses anteriores (já tiveram tempo de ativar)."""
    ini, fim = L._mes_menos(mes, 3), L._mes_menos(mes, 1)
    p = q(f"""WITH c AS (SELECT conta_id, ANY_VALUE(invite_code) ic, ANY_VALUE(canal) canal,
                                MIN(CD_SAFRA_AFILIACAO) saf, MAX(ativou_alguma_vez::INT) ativ
                         FROM cubo GROUP BY 1)
              SELECT ic, COUNT(*) n, AVG(ativ) ativ FROM c
              WHERE canal = 'Parceiro' AND saf BETWEEN {ini} AND {fim} GROUP BY 1""")
    p = p[(p["n"] >= PARCEIRO_MIN_CONTAS) & (p["ativ"] < PARCEIRO_MAX_ATIV)].sort_values("n", ascending=False)
    return [{"parceiro": r.ic, "afiliados": int(r.n), "ativacao": float(r.ativ)} for r in p.itertuples()]


# ------------------------------------------------------------------ 2. medir (D+30)
def medir(mes: int, mem: dict) -> list[dict]:
    """Efeito das ações do ciclo anterior: Δ receita (mês atual − mês da ação), acionadas × controle."""
    alvo = [a for a in mem["acoes"] if mes_seguinte(a["mes"]) == mes]
    if not alvo:
        return []
    acoes = pd.DataFrame(alvo)
    acoes["canal"] = acoes.get("canal", "vendedor")
    depois = q(f"SELECT conta_id, receita_liquida r_depois FROM cubo WHERE CD_MES = {mes}")
    acoes = acoes.merge(depois, on="conta_id", how="left").fillna({"r_depois": 0.0})
    acoes["delta"] = acoes["r_depois"] - acoes["r_antes"]
    res = []
    for (canal, sit), g in acoes.groupby(["canal", "situacao"]):
        a, h = g[g["grupo"] == "acionar"]["delta"], g[g["grupo"] == "holdout"]["delta"]
        res.append({"mes_acao": int(g["mes"].iloc[0]), "mes_medido": mes, "canal": canal, "situacao": sit,
                    "n_a": int(len(a)), "soma_a": float(a.sum()), "soma2_a": float((a ** 2).sum()),
                    "n_h": int(len(h)), "soma_h": float(h.sum()), "soma2_h": float((h ** 2).sum()),
                    "valor_a": float(g.loc[g["grupo"] == "acionar", "valor"].sum())})
    return res


def _efeito(n_a, s_a, s2_a, n_h, s_h, s2_h):
    """Diferença de médias (acionadas − controle) e erro-padrão (Welch)."""
    if n_a < 2 or n_h < 2:
        return None, None
    m_a, m_h = s_a / n_a, s_h / n_h
    v_a = max(s2_a / n_a - m_a ** 2, 0) * n_a / (n_a - 1)
    v_h = max(s2_h / n_h - m_h ** 2, 0) * n_h / (n_h - 1)
    return m_a - m_h, math.sqrt(v_a / n_a + v_h / n_h)


def _acumulado(mem: dict) -> pd.DataFrame:
    """Medições somadas por canal × situação (todas os ciclos), com efeito, erro e leitura."""
    if not mem["medicoes"]:
        return pd.DataFrame()
    med = pd.DataFrame(mem["medicoes"])
    med["canal"] = med.get("canal", "vendedor")
    cols = ["n_a", "soma_a", "soma2_a", "n_h", "soma_h", "soma2_h", "valor_a"]
    tot = med.groupby(["canal", "situacao"])[cols].sum().reset_index()
    ef = [_efeito(r.n_a, r.soma_a, r.soma2_a, r.n_h, r.soma_h, r.soma2_h) for r in tot.itertuples()]
    tot["efeito"] = [e for e, _ in ef]
    tot["erro"] = [s for _, s in ef]
    return tot


# ------------------------------------------------------------------ 3. aprender
def aprender(mem: dict, mes: int) -> list[dict]:
    """Recalibra o fator de prioridade do VENDEDOR por situação — só com evidência."""
    tot = _acumulado(mem)
    if tot.empty:
        return []
    decisoes = []
    for r in tot[tot["canal"] == "vendedor"].itertuples():
        fator = mem["fatores"].get(r.situacao, L.FATOR.get(r.situacao, 0.1))
        d = {"mes": mes, "situacao": r.situacao, "n_a": int(r.n_a), "n_h": int(r.n_h), "fator_antes": fator,
             "efeito": None if r.efeito is None else round(r.efeito, 1),
             "erro": None if r.erro is None else round(r.erro, 1)}
        if r.n_a < N_MIN_ACIONAR or r.n_h < N_MIN_HOLDOUT or r.efeito is None:
            d.update(fator_novo=fator, decisao="amostra insuficiente")
        elif r.erro == 0 or abs(r.efeito / r.erro) < Z_MIN:
            d.update(fator_novo=fator, decisao="sem efeito detectável")
        else:
            captura = r.efeito / (r.valor_a / r.n_a) if r.valor_a > 0 else 0.0
            novo = round(0.5 * fator + 0.5 * min(max(captura, 0.05), 1.0), 2)
            mem["fatores"][r.situacao] = novo
            d.update(fator_novo=novo, decisao=f"efeito real (z = {r.efeito / r.erro:.1f})")
        decisoes.append(d)
    return decisoes


# ------------------------------------------------------------------ 4. decidir
def decidir(df: pd.DataFrame, mem: dict, mes: int) -> pd.DataFrame:
    """Marca cada conta com o canal: 'vendedor' (topo), 'agente' (Jota direto), 'parceiro' ou '' (sem ação).

    Ativação primeiro (é a janela que não volta): no M0 quem age é o Jota; no M1 a conta passa para quem trouxe a
    venda — vendedor (entra na lista dele fora da disputa por capacidade) ou parceiro; Ads/indicação, sem dono
    humano, seguem com o Jota.

    Para o resto, o SCORE decide o canal e valor × fator decide a ordem:
    - classe A/B no histórico (`classe_medio`: terços mais valiosos de quem já usou cartão) → disputa a capacidade
      do vendedor por prioridade. É onde o contato humano paga: no win-back de set/26, A/B são 66 de 111 contas e
      96% do valor em jogo. Usa-se o histórico (e não o recente) porque uma conta A que despencou segue valendo a ligação;
    - classe C/D → o Jota fala direto, nas situações em que uma mensagem resolve (cauda + quedas); preço (Reprecificar)
      e relacionamento (Proteger) de conta C/D ficam sem ação: valor baixo e exigem alçada ou contato humano."""
    df = df.copy()
    df["prioridade"] = (df["valor_em_jogo_rs"] * df["situacao"].map(mem["fatores"]).fillna(0.1)).round(0)
    recentes = {(a["conta_id"], a["situacao"]) for a in mem["acoes"] if a["mes"] >= L._mes_menos(mes, COOLDOWN)}
    fora_cooldown = pd.Series([(c, s) not in recentes for c, s in zip(df["conta_id"], df["situacao"])],
                              index=df.index)
    pode = df["situacao"].isin(SITUACOES_ACAO) & (df["grupo"] != "fora") & fora_cooldown
    df["canal_acao"] = ""
    m0 = pode & (df["situacao"] == L.ATIV_M0)
    m1 = pode & (df["situacao"] == L.ATIV_M1)
    df.loc[m0, "canal_acao"] = "agente"
    df.loc[m1, "canal_acao"] = df.loc[m1, "canal"].map({"Vendedor": "vendedor", "Parceiro": "parceiro"}).fillna("agente")
    valiosa = df["classe_medio"].isin(CLASSES_VENDEDOR)                     # o score decide quem fala
    for vend, g in df[pode & (df["canal_acao"] == "") & valiosa].groupby("vendedor"):
        vagas = max(CAPACIDADE - int(((df["vendedor"] == vend) & (df["canal_acao"] == "vendedor")).sum()), 0)
        topo = (g.sort_values("prioridade", ascending=False)
                  .groupby("situacao", sort=False).head(L.POR_SITUACAO)       # lista balanceada
                  .sort_values("prioridade", ascending=False).head(vagas))
        df.loc[topo.index, "canal_acao"] = "vendedor"
    livre = pode & (df["canal_acao"] == "")
    cauda = livre & df["situacao"].isin(CAUDA)                                # A/B que não coube + C/D da cauda
    quedas_cd = livre & ~valiosa & df["situacao"].isin([L.WIN, L.QUEDA])      # queda em conta C: o Jota pergunta
    df.loc[cauda | quedas_cd, "canal_acao"] = "agente"
    return df


# ------------------------------------------------------------------ 5. agir (redação)
def redigir_diario(vend: str, g: pd.DataFrame, antes: dict, mes: int) -> str:
    """Resumo diário da carteira: % por situação, ▲▼ desde o último resumo, até 3 novidades (sem controle)."""
    n = len(g)
    cont = g["situacao"].value_counts()
    risco = float(g.loc[g["situacao"].isin([L.WIN, L.QUEDA]), "valor_em_jogo_rs"].sum())
    ordem = sorted(cont.index, key=lambda s: L.ORDEM[s])
    itens = []
    for s in ordem:
        delta = int(cont[s] - antes.get("sit", {}).get(s, cont[s])) if antes else 0
        seta = f" ▲{delta}" if delta > 0 else (f" ▼{-delta}" if delta < 0 else "")
        itens.append(f"{MARCA[s]} {CURTO[s]} {cont[s]} ({cont[s] / n:.0%}){seta}")
    linhas = [f"*Bom dia, {vend}* · sua carteira hoje: {n} clientes _(base até {nome_mes(mes)})_"]
    linhas += [" · ".join(itens[i:i + 3]) for i in range(0, len(itens), 3)]
    d_risco = risco - antes.get("risco", risco) if antes else 0
    var = f" ({'▲' if d_risco > 0 else '▼'} {rs(abs(d_risco))} desde o último resumo)" if round(d_risco) else ""
    linhas.append(f"Receita em risco: *{rs(risco)}/mês*{var}")
    nov = g[g["novidade"] & (g["grupo"] != "holdout")].sort_values("valor_em_jogo_rs", ascending=False)
    if len(nov):
        linhas += ["", "*Novidade:*"]
        for r in nov.head(NOVIDADES_DIA).itertuples():
            linhas.append(f"• {r.conta_id} ({r.segmento}) entrou em {CURTO[r.situacao]} "
                          f"(~{rs(r.valor_em_jogo_rs)}/mês) → {NOVIDADE[r.situacao]}")
        if len(nov) > NOVIDADES_DIA:
            linhas.append(f"• e mais {len(nov) - NOVIDADES_DIA} na planilha da semana.")
    n_ag = int(((g["canal_acao"] == "agente") & (g["grupo"] == "acionar")).sum())
    if n_ag:
        linhas += ["", f"_Estou falando direto com {n_ag} clientes seus (os novos e os de menor valor no score) — "
                       "te aviso quem responder._"]
    return "\n".join(linhas) + "\n"


def redigir_semana(vend: str, g: pd.DataFrame, n_carteira: int, n_agente: int, mes: int) -> str:
    """Lista da semana (segunda): só o topo da carteira, por cliente, com motivo e ação."""
    linhas = [f"*Fala Tap · sua lista da semana — {vend}*",
              f"_base até {nome_mes(mes)} · {contas(len(g))} para você · {rs(g['valor_em_jogo_rs'].sum())}/mês em jogo_", ""]
    for sit, gs in g.groupby("situacao", sort=False):
        linhas.append(f"{MARCA.get(sit, '•')} *{sit}* ({len(gs)})")
        for i, r in enumerate(gs.itertuples(), 1):
            linhas.append(f"{i}. {r.conta_id} · {r.segmento} — {r.motivo}")
            linhas.append(f"   → {r.acao_sugerida}")
        linhas.append("")
    linhas += [f"📎 Sua carteira completa ({n_carteira} clientes, por prioridade) está na planilha anexa.",
               f"🤖 Outros {n_agente} clientes (os novos e os de classe C/D no score) eu contato direto no WhatsApp — "
               "você recebe quem responder.",
               "", "Responda cada conta com ✅ resolvido · ⏳ em andamento · ❌ sem retorno.",
               "Em 30 dias eu comparo estas contas com um grupo de controle e conto o que funcionou."]
    return "\n".join(linhas) + "\n"


def redigir_comerciante(r) -> str:
    """Mensagem do agente direto ao comerciante (cauda). Ponto de troca por um LLM conversacional."""
    if r.situacao == L.ATIV_M0:
        return ("Oi! Bem-vindo ao Fala Tap 👋 Sua conta já está pronta para receber cartão no próprio celular. "
                "Quer fazer a primeira venda comigo agora? Te guio em 2 minutos, por aqui mesmo.")
    if r.situacao == L.ATIV_M1:
        return ("Oi! Faz um mês que você abriu a conta e ainda não recebeu nenhum cartão pelo Tap. "
                "Travou em alguma coisa? Me conta que eu resolvo com você agora.")
    if r.situacao == L.CROSS:
        return (f"Oi! Vi que você recebeu {rs(r.pix_fim)} em Pix pelo Jota este mês. Sabia que dá para aceitar "
                "cartão no mesmo celular, sem maquininha? Quer que eu ative o Fala Tap para você agora?")
    if r.situacao == L.REAT_PIX:
        return ("Oi! Notei que este mês você recebeu só Pix, sem vendas no cartão pelo Tap. Aconteceu alguma coisa? "
                "Se quiser, te ajudo a voltar a aceitar cartão em 1 minuto.")
    if r.situacao == L.ATIV:
        return ("Oi! Sua conta Fala Tap está pronta, mas ainda não teve a primeira venda no cartão. "
                "Posso te mostrar como fazer a primeira agora? Leva 2 minutos.")
    if r.situacao == L.D0:
        return ("Oi! Você vende bastante no cartão. Quer receber no mesmo dia (D0) em vez de no dia seguinte? "
                "Posso ativar para você.")
    if r.situacao in (L.WIN, L.QUEDA):     # só contas C/D chegam aqui (A/B vão para o vendedor)
        return ("Oi! Notei que suas vendas no cartão pelo Tap caíram este mês. Aconteceu alguma coisa? "
                "Se algo travou ou se recebeu uma proposta melhor, me conta que eu vejo com você.")
    return ""


def resumo_parceiros(mes: int) -> pd.DataFrame:
    """Uma linha por parceiro no mês: modelo de remuneração, indicados, ativos no cartão, receita e remuneração."""
    return q(f"""SELECT invite_code ic, ANY_VALUE(parceiro_tipo) tipo, ANY_VALUE(parceiro_modelo) modelo,
                        ANY_VALUE(parceiro_regra) regra, COUNT(*) n, SUM(ativo_mes::INT) ativas,
                        SUM(receita_liquida) receita, SUM(remuneracao_parceiro) remuneracao
                 FROM cubo WHERE CD_MES = {mes} AND canal = 'Parceiro' GROUP BY 1 ORDER BY n DESC""")


def redigir_parceiro(p, g: pd.DataFrame, mes: int) -> str:
    """Resumo mensal ao parceiro: como estão os indicados dele e quem ele pode ajudar a ativar.
    Só entram contas acionáveis (o controle sorteado fica fora também aqui)."""
    ganha_com_tpv = p.modelo in ("Rebate", "Overpricing")          # parceiro recebe % do TPV de cartão
    linhas = [f"*Fala Tap · seus indicados em {nome_mes(mes)} — {p.ic}*", "",
              f"- {p.n} indicados · *{p.ativas / p.n:.0%} vendem no cartão* · sua remuneração no mês: *{rs(p.remuneracao)}* "
              f"({p.regra})."]
    acao = g[g["grupo"] == "acionar"]
    m1 = acao[acao["canal_acao"] == "parceiro"].sort_values("valor_em_jogo_rs", ascending=False)
    m0 = acao[acao["situacao"] == L.ATIV_M0]
    if len(m1):
        linhas += ["", f"🎯 *{contas(len(m1))} que você indicou passaram o 1º mês sem vender no cartão — agora é com você.* "
                   "Quem não ativa no começo quase nunca ativa depois: vale uma visita para fazer a 1ª venda junto "
                   f"(~{rs(m1['valor_em_jogo_rs'].sum())}/mês"
                   + (", e a sua remuneração sobe junto" if ganha_com_tpv else "") + "):"]
        for r in m1.head(10).itertuples():
            linhas.append(f"• {r.conta_id} · {r.segmento}")
        if len(m1) > 10:
            linhas.append(f"• e mais {len(m1) - 10} na planilha anexa.")
    if len(m0):
        linhas += ["", f"🆕 O Jota está guiando a 1ª venda de {contas(len(m0))} que você indicou e abriram conta este mês. "
                   "Quem não ativar até o fim do mês volta para você."]
    parados = acao[acao["situacao"].isin([L.ATIV, L.REAT_PIX, L.CROSS])].sort_values("valor_em_jogo_rs", ascending=False)
    quedas = acao[acao["situacao"].isin([L.WIN, L.QUEDA])]
    if len(parados):
        extra = (f" Se elas ativarem, são ~{rs(parados['valor_em_jogo_rs'].sum())}/mês de receita a mais no Jota"
                 + (" — e a sua remuneração sobe junto, porque ela é sobre o TPV de cartão." if ganha_com_tpv else "."))
        linhas += ["", f"🚀 *Outras {contas(len(parados))} indicadas, mais antigas, ainda não vendem no cartão* (abriram a "
                   "conta há mais tempo ou só recebem Pix)." + extra]
        linhas.append("Se puder, um lembrete seu (nós também mandamos mensagem): "
                      + ", ".join(r.conta_id for r in parados.head(5).itertuples())
                      + (f" e mais {len(parados) - 5} na planilha." if len(parados) > 5 else "."))
    if len(quedas):
        linhas += ["", f"- 🔴 {contas(len(quedas))} indicadas caíram no cartão este mês; nós já estamos cuidando (vendedor ou Jota)."]
    linhas += ["", "_Responda com o nome de quem você já contatou e eu atualizo a lista._"]
    return "\n".join(linhas) + "\n"


def redigir_lideranca(mes: int, sinais: dict, df: pd.DataFrame, medicoes: list[dict],
                      decisoes: list[dict], mem: dict) -> str:
    env = df[(df["canal_acao"] == "vendedor") & (df["grupo"] == "acionar")]
    ag = df[(df["canal_acao"] == "agente") & (df["grupo"] == "acionar")]
    ctl = df[(df["canal_acao"] != "") & (df["grupo"] == "holdout")]
    urg = (df[(df["situacao"] == L.WIN) & (df["valor_em_jogo_rs"] >= URGENTE_RS) & (df["grupo"] == "acionar")]
           .sort_values("valor_em_jogo_rs", ascending=False))
    grandes = (df[(df["vendedor"] == "sem owner") & (df["receita_recente"] >= CONTA_GRANDE_RS)]
               .sort_values("receita_recente", ascending=False))
    L_ = [f"*Fala Tap · resumo do agente — {nome_mes(mes)}*", ""]

    L_.append("*1. O que mudou*")
    cl = sinais["classes"]
    mov = (f"; desde o último ciclo, {sinais['subiram_classe']} subiram e {sinais['cairam_classe']} caíram de classe "
           f"({sinais['cairam_de_ab']} saíram de A/B)") if mem.get("ultima_classe") else ""
    L_.append(f"- *Score da carteira:* A {cl['A']} · B {cl['B']} · C {cl['C']} · D {cl['D']} (D = nunca passou cartão){mov}.")
    L_.append(f"- {contas(sinais['novos_winback'])} entraram em queda forte no cartão e "
              f"{sinais['novos_volta_pix']} voltaram a só receber Pix desde o último ciclo.")
    L_.append(f"- Receita em risco (quedas forte e moderada): *{rs(sinais['receita_em_risco'])}/mês*.")
    L_.append("")

    L_.append("*2. Alertas*")
    L_.append(f"🔴 *Win-back grande* — {contas(len(urg))} perderam ≥ {rs(URGENTE_RS)}/mês "
              f"({rs(urg['valor_em_jogo_rs'].sum())}/mês no total). Maiores:")
    for r in urg.head(5).itertuples():
        L_.append(f"  • {r.conta_id} · {r.segmento} · {r.vendedor}: −{r.queda:.0%} no cartão, ~{rs(r.valor_em_jogo_rs)}/mês")
    top = df[df["situacao"].isin([L.WIN, L.QUEDA]) & (df["classe_medio"] == "A") & (df["grupo"] == "acionar")]
    if len(top):
        na_lista = int((top["canal_acao"] == "vendedor").sum())
        L_.append(f"⭐ *Contas classe A em queda* — {contas(len(top))} do terço mais valioso no score caíram no cartão "
                  f"({rs(top['valor_em_jogo_rs'].sum())}/mês em jogo); {na_lista} já estão na lista dos vendedores"
                  + (f", {len(top) - na_lista} esperam vaga — vale reforço." if len(top) > na_lista else "."))
    for p in sinais["parceiros"]:
        L_.append(f"🤝 *Parceiro que não ativa* — {p['parceiro']}: {p['afiliados']} afiliados nos últimos 3 meses, "
                  f"só {p['ativacao']:.0%} ativaram. Rever a remuneração (pagar por ativação, não por cadastro).")
    if len(grandes):
        L_.append(f"👤 *Conta grande sem dono* — {contas(len(grandes))} sem vendedor com receita ≥ {rs(CONTA_GRANDE_RS)}/mês "
                  f"({rs(grandes['receita_recente'].sum())}/mês). Distribuir: "
                  + ", ".join(f"{r.conta_id} ({rs(r.receita_recente)})" for r in grandes.head(5).itertuples()) + ".")
    L_.append("")

    L_.append("*3. O que foi feito*")
    a0 = df[(df["situacao"] == L.ATIV_M0) & (df["grupo"] == "acionar") & (df["canal_acao"] != "")]
    a1 = df[(df["situacao"] == L.ATIV_M1) & (df["grupo"] == "acionar") & (df["canal_acao"] != "")]
    if len(a0) or len(a1):
        dono = a1["canal_acao"].value_counts()
        L_.append(f"- *Ativação (a janela é o 1º mês):* {contas(len(a0))} novas sem cartão com o Jota no WhatsApp; "
                  f"{contas(len(a1))} passaram o 1º mês sem ativar e foram para quem trouxe: vendedor {dono.get('vendedor', 0)}, "
                  f"parceiro {dono.get('parceiro', 0)}, Jota {dono.get('agente', 0)} (Ads/indicação, sem dono) — "
                  f"{rs(a1['valor_em_jogo_rs'].sum())}/mês em jogo.")
    L_.append(f"- *Vendedores:* {contas(len(env))} na lista da semana ({rs(env['valor_em_jogo_rs'].sum())}/mês em jogo): "
              + ", ".join(f"{CURTO[s]} {n}" for s, n in env["situacao"].value_counts().items()) + ".")
    L_.append(f"- *Agente direto (WhatsApp):* {contas(len(ag))} contatadas ({rs(ag['valor_em_jogo_rs'].sum())}/mês "
              "em potencial): " + ", ".join(f"{CURTO[s]} {n}" for s, n in ag["situacao"].value_counts().items()) + ".")
    so = env[env["vendedor"] == "sem owner"]
    L_.append(f"- *Sem owner:* {contas(len(so))} prioritárias em `sem_owner_semana.md` aguardando um dono.")
    L_.append(f"- *Controle:* {contas(len(ctl))} sorteadas ficaram sem contato, para medir o efeito.")
    L_.append("")

    L_.append("*4. Funcionou?*")
    tot = _acumulado(mem)
    if tot.empty:
        L_.append("- Primeiro ciclo: a primeira leitura sai daqui a 30 dias.")
    else:
        prontos = tot[(tot["n_a"] >= N_MIN_ACIONAR) & (tot["n_h"] >= N_MIN_HOLDOUT) & tot["efeito"].notna()]
        for r in prontos.itertuples():
            claro = r.erro and abs(r.efeito / r.erro) >= Z_MIN
            quem = "vendedor" if r.canal == "vendedor" else "agente direto"
            L_.append(f"- {CURTO[r.situacao]} ({quem}): as acionadas renderam {rs(abs(r.efeito))}/mês "
                      f"{'a mais' if r.efeito >= 0 else 'a menos'} por conta que o controle — "
                      + ("diferença *real*." if claro else "ainda *dentro do ruído*."))
        faltam = len(tot) - len(prontos)
        if faltam:
            L_.append(f"- Em {faltam} frentes ainda não há amostra para concluir (precisa de ≥ {N_MIN_ACIONAR} "
                      f"acionadas e {N_MIN_HOLDOUT} de controle acumuladas).")
    mud = [d for d in decisoes if d["fator_novo"] != d["fator_antes"]]
    L_.append("- Prioridades: " + ("ajustadas em " + ", ".join(f"{CURTO[d['situacao']]} ({d['fator_antes']}→{d['fator_novo']})"
                                                            for d in mud) if mud else "mantidas (sem evidência para mudar).")
              )
    return "\n".join(L_) + "\n"


def agir(mes: int, df: pd.DataFrame, texto_lideranca: str, mem: dict) -> Path:
    pasta = OUT / "caixa_saida" / str(mes)
    pasta.mkdir(parents=True, exist_ok=True)
    for f in list(pasta.glob("*.md")) + list(pasta.glob("*.csv")):
        f.unlink()
    # o produto do passo 0: o score de cada conta neste mês (base das decisões abaixo)
    df[["conta_id", "vendedor", "canal", "segmento", "score_acum_medio", "score_acum_recente", "classe_medio",
        "classe_recente", "flag_cross_sell", "situacao", "canal_acao"]] \
        .sort_values("score_acum_medio", ascending=False).round(1) \
        .to_csv(pasta / "score_contas.csv", index=False, encoding="utf-8-sig")
    resumo = {}
    for vend, g in df.groupby("vendedor"):
        s = slug(vend)
        antes = mem.get("ultimo_resumo", {}).get(vend, {})
        (pasta / f"{s}_diario.md").write_text(redigir_diario(vend, g, antes, mes), encoding="utf-8")
        topo = g[(g["canal_acao"] == "vendedor") & (g["grupo"] == "acionar")] \
            .sort_values(["ordem", "prioridade"], ascending=[True, False])
        n_ag = int(((g["canal_acao"] == "agente") & (g["grupo"] == "acionar")).sum())
        (pasta / f"{s}_semana.md").write_text(redigir_semana(vend, topo, len(g), n_ag, mes), encoding="utf-8")
        cart = g.sort_values(["ordem", "prioridade"], ascending=[True, False]).copy()
        ctl = cart["grupo"] == "holdout"             # controle: o vendedor não vê motivo nem ação
        cart.loc[ctl, ["motivo", "acao_sugerida"]] = ["—", "sem ação nesta rodada"]
        cart["quem_age"] = cart["canal_acao"].map({"vendedor": "você", "agente": "agente (WhatsApp)",
                                                   "parceiro": "parceiro"}).fillna("")
        cart.loc[ctl, "quem_age"] = ""
        cart[["conta_id", "segmento", "situacao", "motivo", "acao_sugerida", "quem_age", "valor_em_jogo_rs",
              "score_acum_medio", "score_acum_recente", "classe_medio", "classe_recente"]].round(1) \
            .to_csv(pasta / f"{s}_carteira.csv", index=False, encoding="utf-8-sig")
        resumo[vend] = {"sit": {k: int(v) for k, v in g["situacao"].value_counts().items()},
                        "risco": float(g.loc[g["situacao"].isin([L.WIN, L.QUEDA]), "valor_em_jogo_rs"].sum())}
    ag = df[(df["canal_acao"] == "agente") & (df["grupo"] == "acionar")].copy()
    ag["mensagem"] = [redigir_comerciante(r) for r in ag.itertuples()]
    ag[["conta_id", "vendedor", "segmento", "situacao", "valor_em_jogo_rs", "mensagem"]] \
        .to_csv(pasta / "agente_direto.csv", index=False, encoding="utf-8-sig")
    exemplos = ["*Agente direto — o que o comerciante recebe no WhatsApp*", ""]
    for sit, g in ag.groupby("situacao", sort=False):
        exemplos += [f"{MARCA[sit]} *{sit}* — {contas(len(g))}", f"> {g['mensagem'].iloc[0]}", ""]
    (pasta / "agente_direto.md").write_text("\n".join(exemplos), encoding="utf-8")
    ic = q(f"SELECT conta_id, invite_code ic FROM cubo WHERE CD_MES = {mes} AND canal = 'Parceiro'")
    dp = df.merge(ic, on="conta_id")
    for p in resumo_parceiros(mes).itertuples():
        g = dp[dp["ic"] == p.ic]
        (pasta / f"parceiro_{L._slug(p.ic)}.md").write_text(redigir_parceiro(p, g, mes), encoding="utf-8")
        anexo = g[(g["grupo"] == "acionar") & (g["situacao"].isin([L.ATIV, L.REAT_PIX, L.CROSS])
                                               | (g["canal_acao"] == "parceiro"))] \
            .sort_values(["ordem", "valor_em_jogo_rs"], ascending=[True, False])
        anexo[["conta_id", "segmento", "situacao", "acao_sugerida"]] \
            .to_csv(pasta / f"parceiro_{L._slug(p.ic)}.csv", index=False, encoding="utf-8-sig")
    (pasta / "lideranca.md").write_text(texto_lideranca, encoding="utf-8")
    mem["ultimo_resumo"] = resumo
    return pasta


# ------------------------------------------------------------------ 6. lembrar + ciclo
def registrar_acoes(mem: dict, df: pd.DataFrame, mes: int) -> None:
    for r in df[df["canal_acao"] != ""].itertuples():
        mem["acoes"].append({"mes": mes, "conta_id": r.conta_id, "situacao": r.situacao, "grupo": r.grupo,
                             "canal": r.canal_acao, "vendedor": r.vendedor, "valor": float(r.valor_em_jogo_rs),
                             "r_antes": float(r.r_fim) if pd.notna(r.r_fim) else 0.0})


def escrever_diario(mes: int, sinais: dict, df: pd.DataFrame, medicoes: list[dict], decisoes: list[dict]) -> str:
    vend = df[(df["canal_acao"] == "vendedor") & (df["grupo"] == "acionar")]
    ag = df[(df["canal_acao"] == "agente") & (df["grupo"] == "acionar")]
    cl = sinais["classes"]
    partes = [f"## Ciclo {nome_mes(mes)}",
              f"**Pontuei:** score de {sinais['contas']} contas → A {cl['A']} · B {cl['B']} · C {cl['C']} · D {cl['D']}; "
              f"{sinais['subiram_classe']} subiram e {sinais['cairam_classe']} caíram de classe desde o ciclo anterior.",
              f"**Vi:** {sinais['contas']} contas; {sinais['novos_winback']} novas quedas fortes, "
              f"{sinais['novos_volta_pix']} voltas ao Pix; {rs(sinais['receita_em_risco'])}/mês em risco; "
              f"{len(sinais['parceiros'])} parceiro(s) abaixo de {PARCEIRO_MAX_ATIV:.0%} de ativação."]
    if medicoes:
        det = "; ".join(
            f"{m['canal']}/{CURTO[m['situacao']]} n={m['n_a']}×{m['n_h']}"
            + ("" if (e := _efeito(m['n_a'], m['soma_a'], m['soma2_a'], m['n_h'], m['soma_h'], m['soma2_h']))[0] is None
               else f" Δ={e[0]:+.0f}±{2 * e[1]:.0f}")
            for m in medicoes)
        partes.append(f"**Medi (D+30 do ciclo anterior, Δ receita acionadas − controle, ±2 erros-padrão):** {det}.")
    if decisoes:
        partes.append("**Aprendi:** " + "; ".join(
            f"{CURTO[d['situacao']]} {d['fator_antes']}→{d['fator_novo']} ({d['decisao']}, n={d['n_a']}×{d['n_h']})"
            for d in decisoes) + ".")
    partes.append(f"**Fiz:** {len(vend)} contas para {vend['vendedor'].nunique()} carteiras "
                  f"({rs(vend['valor_em_jogo_rs'].sum())}/mês) + {len(ag)} contatos diretos do agente; "
                  f"{int(((df['canal_acao'] != '') & (df['grupo'] == 'holdout')).sum())} no controle.")
    return "\n\n".join(partes) + "\n"


def ciclo(mes: int, mem: dict) -> dict:
    acc, sinais_score = pontuar(mes, mem)          # 0. o score vem primeiro: tudo depois usa ele
    df, sinais = perceber(mes, mem, acc)
    sinais.update(sinais_score)
    medicoes = medir(mes, mem)
    mem["medicoes"].extend(medicoes)
    decisoes = aprender(mem, mes)
    mem["aprendizado"].extend(decisoes)
    df = decidir(df, mem, mes)
    texto = redigir_lideranca(mes, sinais, df, medicoes, decisoes, mem)
    pasta = agir(mes, df, texto, mem)
    registrar_acoes(mem, df, mes)
    mem["ultima_situacao"] = dict(zip(df["conta_id"], df["situacao"]))
    mem["ultima_classe"] = dict(zip(acc["conta_id"], acc["classe_recente"].astype(str)))
    mem["ultimo_mes"] = mes
    diario = escrever_diario(mes, sinais, df, medicoes, decisoes)
    mem["ciclos"].append({"mes": mes,
                          "vendedor": int(((df["canal_acao"] == "vendedor") & (df["grupo"] == "acionar")).sum()),
                          "agente": int(((df["canal_acao"] == "agente") & (df["grupo"] == "acionar")).sum()),
                          "controle": int(((df["canal_acao"] != "") & (df["grupo"] == "holdout")).sum()),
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


if __name__ == "__main__":
    main()
