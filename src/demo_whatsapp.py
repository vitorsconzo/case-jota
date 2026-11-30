"""Demonstração ao vivo: roda o agente sobre a base e mostra as mensagens numa simulação do WhatsApp do Jota.

    python src/demo_whatsapp.py              # roda o agente (replay jun→set/26, ~8 s) e abre a tela no navegador
    python src/demo_whatsapp.py --sem-rodar  # só monta a tela com a última saída do agente (plano B, sem rodar)
    python src/demo_whatsapp.py --nao-abrir  # gera o HTML sem abrir o navegador

O que acontece:
1. O agente roda de verdade (pontuar → perceber → medir → aprender → decidir → agir → lembrar), mês a mês,
   sem olhar o futuro. O terminal mostra o diário de cada ciclo.
2. As mensagens que ele escreveu para o último mês (caixa de saída) viram conversas: liderança, cada vendedor,
   os parceiros e exemplos de comerciantes que o Jota aborda direto.
3. A tela é um HTML local e offline (outputs/agente/whatsapp.html): nada é enviado para fora, sem custo.
   Em produção, o mesmo texto sai pelo WhatsApp do Jota; aqui é só a vitrine.
"""
from datetime import datetime
from pathlib import Path
import argparse
import html
import json
import re
import sys
import webbrowser

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agente as A  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

TELA = A.OUT / "whatsapp.html"


# ------------------------------------------------------------------ 1. rodar o agente
def rodar_agente(desde: int = 202606) -> int:
    meses = [m for m in A.meses_da_base() if m >= desde]
    A.OUT.mkdir(parents=True, exist_ok=True)
    (A.OUT / "diario.md").write_text("# Diário do agente (replay)\n\n", encoding="utf-8")
    mem = A.memoria_nova()
    for m in meses:
        print(f"\n▶ Ciclo {A.nome_mes(m)}: pontuar → perceber → medir → aprender → decidir → agir → lembrar")
        mem = A.ciclo(m, mem)
    A.recortar()
    return meses[-1]


# ------------------------------------------------------------------ 2. texto do agente → bolhas do WhatsApp
def formatar(texto: str) -> str:
    """Markdown do WhatsApp (*negrito*, _itálico_, `código`, > citação) → HTML seguro."""
    codigos = []

    def guarda(m):
        codigos.append(html.escape(m.group(1)))
        return f"\x00{len(codigos) - 1}\x00"

    t = re.sub(r"`([^`]+)`", guarda, texto)
    t = html.escape(t)
    t = re.sub(r"\*([^*\n]+)\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w])_([^_\n]+)_(?![\w])", r"<i>\1</i>", t)
    linhas = []
    for ln in t.split("\n"):
        if ln.startswith("&gt; "):
            ln = f'<span class="cit">{ln[5:]}</span>'
        linhas.append(ln)
    t = "<br>".join(linhas)
    return re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{codigos[int(m.group(1))]}</code>", t)


def bolhas(md: str, hora: str) -> list[dict]:
    """Um bloco de texto separado por linha em branco = uma mensagem (como o agente mandaria em sequência)."""
    return [{"html": formatar(b.strip()), "hora": hora} for b in re.split(r"\n\s*\n", md.strip()) if b.strip()]


def montar_conversas(pasta: Path) -> list[dict]:
    conv = []
    lid = pasta / "lideranca.md"
    msgs = bolhas(lid.read_text(encoding="utf-8"), "07:50")
    sc = pasta / "score_contas.csv"
    if sc.exists():   # o produto do 1º passo do agente vai anexo
        msgs.append({"doc": sc.name, "info": f"score de {len(pd.read_csv(sc)):,} contas · classe, flag e quem age".replace(",", "."),
                     "hora": "07:50"})
    conv.append({"nome": "Liderança comercial", "sub": "resumo do agente", "cor": "#111111", "sigla": "LC", "msgs": msgs})
    for diario in sorted(pasta.glob("*_diario.md")):
        slug = diario.name.replace("_diario.md", "")
        nome = "Sem owner (liderança distribui)" if slug == "sem_owner" else slug.replace("_", " ").title()
        msgs = [{"divisor": "Hoje · resumo diário"}] + bolhas(diario.read_text(encoding="utf-8"), "08:00")
        semana = pasta / f"{slug}_semana.md"
        if semana.exists():
            msgs += [{"divisor": "Segunda-feira · lista da semana (+ planilha da carteira anexa)"}]
            msgs += bolhas(semana.read_text(encoding="utf-8"), "08:05")
        cart = pasta / f"{slug}_carteira.csv"
        if cart.exists():
            msgs.append({"doc": cart.name, "info": f"{len(pd.read_csv(cart)):,} clientes por prioridade, com score".replace(",", "."),
                         "hora": "08:05"})
        conv.append({"nome": nome, "sub": "vendedor" if slug != "sem_owner" else "fila da liderança",
                     "cor": "#3B8FE0" if slug != "sem_owner" else "#8a8a8a",
                     "sigla": "SO" if slug == "sem_owner" else "V" + slug[-1].upper(), "msgs": msgs})
    for parc in sorted(pasta.glob("parceiro_*.md")):
        cod = parc.stem.replace("parceiro_", "").upper()
        conv.append({"nome": f"Parceiro {cod}", "sub": "resumo mensal do parceiro", "cor": "#E8B800", "sigla": cod[:2],
                     "msgs": [{"divisor": "Dia 1 · resumo do mês"}] + bolhas(parc.read_text(encoding="utf-8"), "09:00")})
    ag = pasta / "agente_direto.csv"
    if ag.exists():
        d = pd.read_csv(ag)
        ex = d.sort_values("valor_em_jogo_rs", ascending=False).groupby("situacao", sort=False).head(1)
        for i, r in enumerate(ex.itertuples()):
            conv.append({"nome": f"Lojista {r.conta_id}", "sub": f"{r.segmento} · {r.situacao}", "cor": "#E8613C",
                         "sigla": "LJ", "msgs": [{"divisor": "Jota fala direto com o comerciante"}]
                         + bolhas(str(r.mensagem), f"10:{i * 7:02d}")})
    return conv


# ------------------------------------------------------------------ 3. a tela (HTML único, offline)
PAGINA = r"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Jota · agente ao vivo (simulação do WhatsApp)</title>
<style>
*{box-sizing:border-box}body{margin:0;font-family:"Segoe UI",Arial,sans-serif;background:#d1d7db;height:100vh;display:flex;flex-direction:column}
.faixa{background:#FFE84C;color:#111;font-size:13px;padding:7px 16px;display:flex;justify-content:space-between;gap:16px}
.faixa b{font-weight:700}.app{flex:1;display:flex;min-height:0;max-width:1500px;width:100%;margin:0 auto;box-shadow:0 6px 18px rgba(0,0,0,.12)}
.lado{width:33%;min-width:300px;background:#fff;display:flex;flex-direction:column;border-right:1px solid #e9edef}
.topo{background:#f0f2f5;height:60px;display:flex;align-items:center;gap:12px;padding:0 16px;font-weight:600;color:#111}
.lista{overflow-y:auto;flex:1}.item{display:flex;gap:12px;padding:10px 16px;cursor:pointer;border-bottom:1px solid #f0f2f5;align-items:center}
.item:hover{background:#f5f6f6}.item.ativo{background:#f0f2f5}
.av{width:44px;height:44px;border-radius:50%;color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:15px;flex:none}
.it-txt{min-width:0;flex:1}.it-nome{font-size:15.5px;color:#111;display:flex;justify-content:space-between}
.it-nome span{font-size:12px;color:#667781}.it-prev{font-size:13px;color:#667781;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.chat{flex:1;display:flex;flex-direction:column;min-width:0;background:#efeae2}
.cab{background:#f0f2f5;height:60px;display:flex;align-items:center;gap:12px;padding:0 16px;border-left:1px solid #d1d7db}
.cab .nome{font-size:16px;color:#111}.cab .st{font-size:12.5px;color:#667781}
.corpo{flex:1;overflow-y:auto;padding:18px 7%;background:#efeae2 radial-gradient(#e4ddd3 1px,transparent 1px) 0 0/18px 18px}
.msg{background:#fff;border-radius:0 8px 8px 8px;padding:7px 10px 18px;margin:3px 0 8px;max-width:78%;width:fit-content;
 box-shadow:0 1px .5px rgba(11,20,26,.13);font-size:14.2px;line-height:1.42;color:#111b21;position:relative;animation:entra .25s ease-out}
.msg .h{position:absolute;right:9px;bottom:4px;font-size:11px;color:#667781}
.msg code{background:#f0f2f5;padding:0 4px;border-radius:3px;font-size:12.5px}.cit{display:block;border-left:3px solid #E8B800;padding-left:8px;color:#3b4a54}
.div{text-align:center;margin:12px 0}.div span{background:#fff;color:#54656f;font-size:12.5px;padding:5px 12px;border-radius:8px;box-shadow:0 1px .5px rgba(11,20,26,.13)}
.dig{background:#fff;border-radius:0 8px 8px 8px;padding:10px 14px;width:fit-content;box-shadow:0 1px .5px rgba(11,20,26,.13)}
.dig i{display:inline-block;width:7px;height:7px;margin:0 2px;background:#90a4ae;border-radius:50%;animation:pula 1s infinite}
.dig i:nth-child(2){animation-delay:.15s}.dig i:nth-child(3){animation-delay:.3s}
@keyframes pula{0%,60%,100%{transform:translateY(0);opacity:.5}30%{transform:translateY(-4px);opacity:1}}
@keyframes entra{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.doc{display:flex;gap:10px;align-items:center;background:#f5f6f6;border-radius:6px;padding:8px 10px;min-width:280px}
.doc .ic{width:34px;height:40px;background:#1f8f4e;color:#fff;border-radius:4px;display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:700}
.doc .dn{font-weight:600;font-size:13.5px}.doc .di{font-size:12px;color:#667781}
.rodape{background:#f0f2f5;height:58px;display:flex;align-items:center;gap:10px;padding:0 16px;color:#8696a0;font-size:14px}
.rodape .cx{flex:1;background:#fff;border-radius:8px;padding:10px 14px}.bt{border:0;background:#111;color:#FFE84C;border-radius:16px;padding:6px 12px;font-weight:700;cursor:pointer}
</style></head><body>
<div class="faixa"><div><b>Simulação do WhatsApp do Jota</b> · mensagens escritas agora pelo agente (src/agente.py) sobre a base do case · ciclo <b>__MES__</b></div>
<div>gerado em __QUANDO__ · offline, nada é enviado</div></div>
<div class="app"><div class="lado"><div class="topo"><div class="av" style="background:#111;color:#FFE84C">J</div>Jota · Fala Tap</div>
<div class="lista" id="lista"></div></div>
<div class="chat"><div class="cab"><div class="av" id="cav"></div><div><div class="nome" id="cnome"></div><div class="st" id="csub"></div></div>
<div style="flex:1"></div><button class="bt" onclick="abrir(atual,true)">▶ reproduzir</button></div>
<div class="corpo" id="corpo"></div><div class="rodape"><div class="cx">Responda com ✅ resolvido · ⏳ em andamento · ❌ sem retorno</div></div></div></div>
<script>
const C = __DADOS__;
let atual = 0, token = 0;
const lista = document.getElementById('lista'), corpo = document.getElementById('corpo');
const estatico = location.hash.includes('estatico');   // plano B / conferência: tudo aparece de uma vez
function prev(c){const m=c.msgs.find(x=>x.html);const d=document.createElement('div');d.innerHTML=m?m.html:'';return d.textContent;}
function conteudo(m){return m.doc?`<div class="doc"><div class="ic">CSV</div><div><div class="dn">${m.doc}</div><div class="di">${m.info}</div></div></div>`:m.html;}
C.forEach((c,i)=>{const el=document.createElement('div');el.className='item';el.id='it'+i;
 el.innerHTML=`<div class="av" style="background:${c.cor}">${c.sigla}</div><div class="it-txt"><div class="it-nome">${c.nome}<span>${(c.msgs.find(x=>x.hora)||{}).hora||''}</span></div><div class="it-prev">${prev(c)}</div></div>`;
 el.onclick=()=>abrir(i,true);lista.appendChild(el);});
const espera=ms=>new Promise(r=>setTimeout(r,ms));
async function abrir(i,animar){atual=i;const meu=++token;const c=C[i];
 document.querySelectorAll('.item').forEach(e=>e.classList.remove('ativo'));document.getElementById('it'+i).classList.add('ativo');
 const av=document.getElementById('cav');av.style.background=c.cor;av.textContent=c.sigla;
 document.getElementById('cnome').textContent=c.nome;document.getElementById('csub').textContent=c.sub;corpo.innerHTML='';
 for(const m of c.msgs){if(meu!==token)return;
  if(m.divisor){const d=document.createElement('div');d.className='div';d.innerHTML='<span>'+m.divisor+'</span>';corpo.appendChild(d);continue;}
  if(animar&&!estatico){const t=document.createElement('div');t.className='dig';t.innerHTML='<i></i><i></i><i></i>';corpo.appendChild(t);
   corpo.scrollTop=corpo.scrollHeight;await espera(Math.min(450+conteudo(m).length*1.2,1300));if(meu!==token)return;t.remove();}
  const b=document.createElement('div');b.className='msg';if(estatico)b.style.animation='none';
  b.innerHTML=conteudo(m)+'<span class="h">'+m.hora+'</span>';corpo.appendChild(b);
  corpo.scrollTop=corpo.scrollHeight;}
 if(estatico&&location.hash.includes('topo'))corpo.scrollTop=0;}
document.addEventListener('keydown',e=>{if(e.key==='ArrowDown')abrir(Math.min(atual+1,C.length-1),true);if(e.key==='ArrowUp')abrir(Math.max(atual-1,0),true);});
const ini = parseInt((location.hash.match(/chat=(\d+)/)||[])[1]||'0');
abrir(ini,true);
</script></body></html>"""


def gerar_tela(mes: int, destino: Path = TELA) -> Path:
    pasta = A.OUT / "caixa_saida" / str(mes)
    conversas = montar_conversas(pasta)
    pagina = (PAGINA.replace("__DADOS__", json.dumps(conversas, ensure_ascii=False))
              .replace("__MES__", A.nome_mes(mes)).replace("__QUANDO__", datetime.now().strftime("%d/%m/%Y %H:%M")))
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(pagina, encoding="utf-8")
    return destino


def main():
    ap = argparse.ArgumentParser(description="Demo ao vivo: agente → simulação do WhatsApp do Jota")
    ap.add_argument("--sem-rodar", action="store_true", help="não roda o agente; usa a última caixa de saída")
    ap.add_argument("--nao-abrir", action="store_true", help="só gera o HTML")
    ap.add_argument("--saida", type=Path, default=TELA, help="caminho do HTML gerado")
    args = ap.parse_args()
    caixa = A.OUT / "caixa_saida"
    prontos = sorted(int(p.name) for p in caixa.iterdir() if p.name.isdigit()) if caixa.exists() else []
    if args.sem_rodar and prontos:
        mes = prontos[-1]
    else:
        if args.sem_rodar:   # clone novo: ainda não há saída do agente para mostrar → roda uma vez
            print("Ainda não há saída do agente nesta pasta: rodando o agente uma vez (~8 s)...")
        mes = rodar_agente()
    tela = gerar_tela(mes, args.saida)
    print(f"\n📱 Tela pronta: {tela}  ({A.nome_mes(mes)})")
    if not args.nao_abrir:
        webbrowser.open(tela.resolve().as_uri())


if __name__ == "__main__":
    main()
