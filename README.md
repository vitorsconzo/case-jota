# Case Jota — Inteligência Comercial (Fala Tap)

Análise de Sales Ops sobre a base do case da **Jota** (produto **Fala Tap** — transforma o celular em
maquininha tap-to-pay). Tudo **roda sobre os dados**: um cubo analítico `conta × mês` alimenta queries
em SQL (DuckDB), um **score de conta**, a **lista de ação por vendedor** e um **agente** que fecha o ciclo
sozinho — pontua cada conta (score), percebe o que mudou, mede o que funcionou (acionadas × controle), aprende, decide e manda a
mensagem de cada vendedor. Nada de dashboard: a saída é **ação na caixa de entrada**, não um gráfico para alguém abrir.

Toda métrica de oportunidade está em **receita líquida** (fórmula do *leia-me*: `TPV cartão × (taxa − custo)
+ Pix × taxa_Pix − remuneração do parceiro`). Números auditados contra `src/load.py` (fonte).

## Comece aqui (1 comando)

Só precisa de **Python 3.10+** instalado ([python.org](https://www.python.org/downloads/); no Windows, marque
*Add python.exe to PATH*).

```bash
git clone https://github.com/vitorsconzo/case-jota.git
cd case-jota
.\demo          # Windows (ou duplo clique em demo.bat)
./demo.sh       # Mac / Linux
```

Na primeira vez, o `demo` prepara tudo sozinho (cria o `.venv`, instala as dependências e monta o cubo de dados, ~2–3 min).
Depois roda o **agente sobre a base** (~8 s) e abre no navegador as mensagens que ele escreveu, numa simulação local do
WhatsApp do Jota. Sem instalar nada: abra `docs/agente_exemplo/whatsapp_set26.html`.

| Quer ver… | Abra |
|---|---|
| a apresentação | `docs/Jota_Case_Vitor_v2.pdf` |
| o agente rodando | `.\demo` (ou `./demo.sh`) |
| a análise completa | `examples/diagnostico.ipynb` (já vem executado; para rodar de novo, use o kernel do `.venv`) |
| o código do agente | `src/agente.py` |

## Entregáveis

| Arquivo | O que é |
|---|---|
| **`docs/Jota_Case_Vitor_v2.pdf`** (+ `.pptx`) | A **apresentação**: diagnóstico → oportunidades → forecast até fev/27 → o agente (ciclo, o que cada um recebe, holdout, AS IS → TO BE, 30/60/90) + anexo de apoio. |
| **`examples/diagnostico.ipynb`** | Diagnóstico da carteira → 2 dores, oportunidades dimensionadas (Op1 realocar aquisição, Op2 ativar estoque, Op3 expansão com praça-piloto que replica AL, Op D0, Op E reprecificação), preço e win-back (política de desconto invertida, desconto sem retorno, faixa de recuperação) e **forecast até fev/27** (horizonte da meta) em dois cenários alternativos (inércia × com ações a partir de dez/26; retenção em receita; sazonalidade de fim de ano e verão por setor). Cada slide tem título-conclusão + "Raciocínio" + "A conta". |
| **`examples/relatorio_mensal.ipynb`** | Relatório de performance (mensal, atualizável semanalmente): **Parte A — Conquista** (produtividade/ritmo por colaborador, TPV e receita por safra/vendedor/canal/parceiro) e **Parte B — Carteira** (tamanho, churn, TPV/receita por mês + acumulado, composição). Anexo "sem Pix / só cartão". |
| **`examples/score.ipynb`** | Como o **score de conta** é calculado: indicadores, régua da mediana, nota mensal, acumulado médio × recente (EWMA), trajetórias e mapa de win-back. |
| **`examples/lista_semanal.ipynb`** | A **lista de ação por vendedor** (o que chega na segunda): situação de cada conta, motivo, ação sugerida, valor em jogo e prioridade. |
| **`src/agente.py`** + **`docs/agente_exemplo/`** | O **agente autônomo**: ciclo **pontuar (score)** → perceber → medir (D+30) → aprender → decidir → agir → lembrar. Exemplo real da caixa de saída de set/26 (score de cada conta, resumo diário e lista da semana por vendedor, carteira em planilha, mensagens do agente direto ao comerciante, resumo da liderança e diário). |
| **`examples/arquitetura.ipynb`** | A "máquina" como **ciclo do agente** (pontuar → perceber → medir → aprender → decidir → agir → lembrar), o **AS IS → TO BE** (MVP de custo zero × como deve operar no Jota) e a saída real de set/26. |
| **`examples/exemplo_db.ipynb`** | Exemplo de estudo com `db.q("...")` (SQL + pandas). |
| **`docs/concorrencia.md`** | Concorrência nos segmentos priorizados: taxas públicas (InfinitePay, Stone/Ton, PagBank, Mercado Pago) com fonte e data + o que a base mostra (concorrente citado nas negociações, efeito de recusar desconto) + onde o Jota ganha. |
| **`docs/GLOSSARIO.md`** | Dicionário das colunas do cubo + queries dos indicadores. |

## Estrutura

```
src/
  load.py          # leitura da base + receita líquida por conta×mês (premissas P1–P5)
  cube.py          # monta o cubo analítico conta×mês (safras CD_/M_, base ativa, dias úteis…)
  db.py            # db.q("SELECT …") -> DataFrame (DuckDB sobre o cubo)
  run_sql.py       # roda arquivos .sql
  diagnostics.py   # tabelas-base do diagnóstico
  score.py         # score de conta: nota mensal + acumulado médio e recente (EWMA)
  lista_semanal.py # lista de ação por vendedor a partir do score + estado da conta
  agente.py        # agente: pontuar (score) → perceber → medir D+30 → aprender → decidir → agir → lembrar
  demo_whatsapp.py # demo ao vivo: roda o agente e mostra as mensagens numa simulação do WhatsApp
setup.bat / .sh    # prepara o projeto num clone novo (.venv + dependências + cubo)
demo.bat / .sh     # demo ao vivo em 1 comando (chama o setup sozinho na primeira vez)
.github/workflows/ # agente.yml: roda o agente toda segunda (GitHub Actions, gratuito)
sql/               # queries de estudo comentadas (indicadores, temporais, conquista_carteira, ritmo)
docs/              # apresentação (pdf/pptx), GLOSSARIO.md, concorrencia.md, agente_exemplo/
examples/          # notebooks (diagnóstico, relatório, score, lista semanal, arquitetura, exemplo_db)
data/              # base_case_sales_ops.xlsx
outputs/           # gerado pelos scripts (não versionado)
```

## Como rodar

O caminho curto é o `setup` (prepara tudo) + `demo` (roda o agente) acima:

```bash
.\setup         # Windows · Mac/Linux: ./setup.sh  → cria o .venv, instala requirements-dev.txt e monta o cubo
.\demo          # Windows · Mac/Linux: ./demo.sh   → roda o agente e abre a simulação do WhatsApp
```

Passo a passo manual (Python 3.10+; desenvolvido em 3.12):

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (no Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt
pip install -r requirements-dev.txt   # só para abrir/rodar os notebooks

python src/cube.py           # gera outputs/tabelas/cube_conta_mes.csv (valida contra load.py)
python src/score.py          # gera outputs/tabelas/score_mensal.csv e score_contas.csv
python src/lista_semanal.py  # gera outputs/lista_semanal/<vendedor>.csv (+ sem_owner.csv)
python src/agente.py --replay  # agente mês a mês (jun→set/26): outputs/agente/caixa_saida/<mes>/
python src/agente.py           # modo evento: só age se chegou mês novo (é o que o agendador chama)
python src/demo_whatsapp.py    # demo ao vivo: roda o agente (~8 s) e abre as mensagens numa simulação do WhatsApp
                               # (no Windows, atalho: .\demo  ou duplo clique em demo.bat)
```

Depois, abra os notebooks em `examples/` (VS Code / Jupyter). O `db.q()` lê o cubo gerado acima.

## Score e lista semanal

**Onde o score entra (do cálculo à decisão):** `src/score.py` é recalculado a cada ciclo do agente, só com dados até o
mês (sem olhar o futuro) → nota mensal → acumulado (histórico e recente) → **classe** (A/B/C/D) e **flag de cross-sell**
→ na lista, a classe separa Proteger × Acompanhar, a flag muda a ação e o motivo do win-back diz "classe A, vale a
ligação" → no agente, a **classe no histórico decide o canal** (A/B → vendedor; C/D → Jota) e gera o alerta
"contas classe A em queda" para a liderança. A **ordem** continua sendo valor em jogo × fator, em R$. A queda vem do TPV,
não do score: o score mede valor e satura nas contas grandes.

- **Nota mensal** (0–100) por conta×mês, só com indicadores de valor: receita líquida (38%), TPV de
  cartão (23%), % do TPV no cartão (23%) e liquidação D0/D1 (16%). Indicadores contínuos usam a régua
  `v / (v + mediana)` (0,5 na mediana, robusta a outliers). Mês sem atividade = nota ~0, então churn
  e early churn aparecem no score sem flag separada.
- **Pix fora da nota, dentro da ação:** o Pix é taxa zero em 93% do volume (~3,5% da receita), então
  não entra como valor; vira a `flag_cross_sell` (Pix recente > cartão recente).
- **Acumulado:** `score_acum_medio` (média histórica) e `score_acum_recente` (EWMA, meia-vida 1 mês).
  Classes: **D = nunca passou cartão**; A/B/C = tercis das contas com histórico de cartão.
- **Ativação primeiro (a janela é o M0):** das contas que não ativam no mês em que abrem, só ~3% ativam depois. Por isso
  a lista começa por **Ativar no M0** (o Jota guia a 1ª venda no WhatsApp) e **Ativar no M1 · última chamada** (a conta
  passa para quem trouxe a venda: vendedor na lista dele, parceiro no resumo dele; Ads/indicação seguem com o Jota).
- **Lista:** cada conta recebe uma situação (Win-back, Atenção, Reativar cartão, Cross-sell Pix→Tap,
  Ativar, Reprecificar, Oferecer D0, Proteger, Acompanhar), com motivo em frase (no win-back, com o **contexto**:
  sazonal?, desconto recusado?, maquininha anterior), ação sugerida,
  **valor em jogo** em receita líquida e **prioridade = valor × fator**. Uma lista por vendedor + "sem
  owner" para a liderança distribuir.
- **Risco ≠ score:** o win-back é marcado pela **queda do TPV cartão** (>60% vs a média dos 2 meses
  anteriores; 97% dessas contas seguem abaixo da metade no mês seguinte). O score mede **valor**; no
  backtest ele ordena bem a receita futura, mas não antecipa quedas.
- **Trava de preço:** quem negociou taxa nos últimos 6 meses não entra em Reprecificar (recusar desconto leva o TPV a
  ~37% do nível); o motivo avisa "não reajustar agora".
- **Holdout:** ~20% das contas acionáveis ficam como controle (sorteio fixo por hash do `conta_id`) e
  não vão para o vendedor. Em D+30, acionadas × holdout mostram o efeito da ação.

## O agente (fluxo autônomo e contínuo)

A análise vira **operação** sem depender de ninguém. A cada dado novo, `src/agente.py` fecha o ciclo:

| Etapa | O que faz |
|---|---|
| **Pontuar** (primeiro) | Lê a base até o mês corrente (sem olhar o futuro) e calcula o **score** de cada conta: nota mensal → acumulado → classe A/B/C/D + flag de cross-sell. Grava `score_contas.csv` e compara a classe com o ciclo anterior (quem subiu, quem caiu). Tudo depois usa esse score. |
| **Perceber** | Com o score pronto, monta a situação de cada conta e detecta o que **mudou**: contas que entraram em queda forte, que voltaram a só receber Pix, receita em risco. |
| **Medir (D+30)** | Compara a receita das contas **acionadas** no ciclo anterior com a do **controle** sorteado (holdout), situação por situação. |
| **Aprender** | Com amostra suficiente (≥ 30 × 10) e efeito claro (\|z\| ≥ 2), recalibra o **fator** de cada situação (quanto a ação muda o resultado). Sem evidência, mantém o fator de partida e diz por quê. |
| **Decidir** | Quem fala com quem. **Valor em jogo × fator define a ordem; o score define o canal:** classe A/B no histórico vai para o vendedor (no win-back de set/26, A/B são 66 de 111 contas e 96% do valor em jogo), C/D para o Jota direto. **Ativação primeiro:** conta nova sem cartão → o Jota; passou o M0 sem ativar → quem trouxe a venda (vendedor ou parceiro). **Vendedor:** o topo da carteira (até 20 contas/semana; prioridade = valor em jogo × fator) — onde o contato humano muda o resultado. **Agente direto:** a cauda que uma mensagem resolve (cross-sell, ativação, reativar cartão, D0), falando com o comerciante no WhatsApp. **Controle:** ~20% sorteado não recebe nada. |
| **Agir** | **Todo dia** ao vendedor: a carteira por situação (% e ▲▼) + até 3 novidades. **Segunda:** a lista por cliente (só o topo, com motivo, contexto e ação) + a carteira inteira em planilha anexa. **Parceiro (mensal):** seus indicados, % no cartão, remuneração e quem ainda não vende no cartão (ele ajuda a ativar e, no rebate, ganha junto). **Liderança:** o que mudou, alertas (win-back grande, parceiro que não ativa, conta grande sem dono), o que foi feito e se funcionou. |
| **Lembrar** | Grava memória (ações, medições, fatores) e um **diário** do que viu, mediu e decidiu. |

- **Roda sozinho e de graça:** `.github/workflows/agente.yml` (GitHub Actions) toda segunda 08:00 e sob demanda. Em
  produção, o gatilho é a chegada do TPV diário (alerta de queda forte no dia seguinte, não no fim do mês).
- **Escala:** a unidade de envio é o **vendedor**, não o cliente — 1 resumo por dia + 1 lista por semana, tenha ele 400 ou
  80 mil clientes. O que não cabe na agenda humana vai para o agente direto.
- **Demo ao vivo:** `python src/demo_whatsapp.py` roda o agente sobre a base (replay jun→set/26, ~8 s) e abre no navegador
  as mensagens do último ciclo numa **simulação local do WhatsApp do Jota** (liderança com o `score_contas.csv` anexo,
  cada vendedor com resumo diário + lista da semana + planilha, parceiros e lojistas). Offline, sem custo, nada é enviado.
  Sem rodar: abra `docs/agente_exemplo/whatsapp_set26.html` (↑/↓ troca de conversa; `#estatico` no fim da URL mostra tudo de uma vez).
- **Exemplo real:** `docs/agente_exemplo/` (set/26): `score_contas.csv` (o score de cada conta, produto do 1º passo), `lideranca.md`, `<vendedor>_diario.md`, `<vendedor>_semana.md`, a
  planilha `vendedor_b_carteira.csv`, `agente_direto.md` (o que o comerciante recebe), `parceiro_abraselal.md` e
  `parceiro_clubebonus.md` (o que o parceiro recebe) e o `diario.md` técnico do replay.
- **Decisão auditável, redação plugável:** a lógica de decisão é código + dados (dá para explicar cada conta). As
  funções `redigir_*` são o ponto onde um LLM entra para escrever e conversar com o vendedor (no Jota, o próprio
  agente de WhatsApp) — sem tirar a decisão do que é medido.
- **AS IS → TO BE:** `examples/arquitetura.ipynb` compara o que roda hoje (custo zero, base do case) com como deve
  operar no Jota (TPV diário, LLM na conversa com vendedor e comerciante, A/B real, memória no warehouse).
- **Limite honesto:** no replay as contas não foram de fato acionadas, então acionadas × controle é um **teste A/A**
  (efeito ≈ 0, como esperado: valida o sorteio). O efeito real aparece com ação de verdade.

## Premissas-chave

- **Receita líquida** já pronta no cubo (não recomputar da taxa). Custo do cartão 1,00% (D1) / 1,40% (D0).
- **M é 0-indexado** (M0 = mês de referência). `M_ATIVACAO` é nulo antes de ativar.
- **Base ativa** (carteira) = `(TPV cartão + Pix) > R$ 1`; **ativa no cartão** = `TPV cartão > 0`.
- **Abril** inclui base legada (contas pré-abril marcadas em abr): as leituras de ativação começam em **maio**.
- Dados externos (TAM, sazonalidade Q4) vêm de pesquisa pública e estão marcados como tal nos slides.
- Sem custo de Ads, de vendedor nem chargeback na base: a análise **não estima** esses custos.

## Onde usei IA

Desenvolvido com **Claude Code** como par de análise: construção do cubo, das queries, do score e da
lista semanal; geração dos notebooks (storyline + gráficos); e validação cruzada (totais do cubo =
`load.py`, SQL = pandas, backtest do score). As decisões de método, premissas e recortes foram
revisadas e ajustadas manualmente a cada etapa.
