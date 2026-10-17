# Glossário do cubo — Fala Tap Sales Intel

Referência de quem vai ler ou consultar o cubo. Explica **cada coluna** (o que é e
por que existe) e **cada indicador** (definição + query de exemplo + resultado esperado).

Todos os números abaixo saem de `outputs/tabelas/cube_conta_mes.csv`, gerado por
`src/cube.py`, e foram conferidos contra o `src/load.py` (dif 0) e cruzando SQL × pandas (dif 0).

## Como rodar as queries

```python
from db import q                    # src/db.py
df = q("SELECT * FROM cubo LIMIT 5") # 'cubo' = o CSV do cubo; retorna um DataFrame
```

- Notebook de estudo: `examples/exemplo_db.ipynb`
- Queries prontas e comentadas: `sql/indicadores.sql` e `sql/temporais.sql` (rode com `python src/run_sql.py`)

---

## 1. O cubo numa frase

**Uma linha por conta × mês.** Cada linha é o estado de uma conta num mês, com todas as
dimensões para quebrar (canal, parceiro, carteira, praça, segmento...), as medidas de
receita já calculadas e marcações de tempo/ciclo de vida. Todo indicador é uma
**agregação deste cubo** — por isso nenhum número diverge de outro.

Granularidade: 8.078 linhas = 2.000 contas ao longo de abr–set/2026 (a conta aparece a
partir do mês de abertura, ou de abril se foi aberta antes).

---

## 2. Dicionário de colunas

### 2.1 Identificação e mês observado

| Coluna | O que é | Racional |
|---|---|---|
| `conta_id` | id da conta (ex.: C-0001) | chave da conta |
| `mes` | mês observado, texto "AAAA-MM" | legível para humano |
| `CD_MES` | mês observado, inteiro AAAAMM (ex.: 202609) | chave de tempo no padrão de data warehouse; fácil de filtrar e subtrair |
| `dias_uteis_mes` | dias úteis do mês (calendário bancário BR 2026) | denominador dos **ritmos** (novos ÷ dia útil ÷ vendedor); P10 |

### 2.2 Dimensões da conta (de onde a conta veio e como é precificada)

| Coluna | O que é | Racional |
|---|---|---|
| `tipo` | PF ou PJ | perfil do cliente |
| `segmento` | ramo (ex.: Alimentação fora do lar) | quebra por setor |
| `uf`, `cidade` | praça da conta | quebra geográfica / expansão |
| `data_abertura` | data de entrada em base | origem temporal (vira `mes_abertura`) |
| `canal` | Vendedor / Parceiro / Ads / Indicação | como a conta foi adquirida |
| `invite_code` | código do convite (parceiro/vendedor/campanha); vazio = Ads | define taxas e atribuição da venda |
| `owner` | vendedor dono da carteira (A/B/C ou "sem owner") | carteira; quem responde pela conta |
| `plano` | Bronze / Prata / Ouro / Platinum | tabela de taxas |
| `liquidacao` | D0 (mesmo dia) ou D1 (dia seguinte) | D0 custa mais e cobra mais |
| `taxa_cartao_pct` | taxa de cartão **atual** (pós-negociação) | preço que o cliente paga hoje |
| `taxa_pix_pct` | taxa de Pix (0 na maioria; 0,49% em MERIDIANO/VALEPAY01) | receita de Pix |
| `entrou_com_taxa_zero` | sim/não — isenção nas 1 as vendas | afeta a receita do 1º mês |
| `maquininha_anterior` | concorrente de origem | de quem ganhamos a conta |

### 2.3 Dimensões do parceiro (vindas da aba `parceiros` pelo `invite_code`)

| Coluna | O que é | Racional |
|---|---|---|
| `parceiro_tipo` | tipo do parceiro (cooperativa, associação, subcredenciadora...) | perfil do canal parceiro |
| `parceiro_modelo` | Rebate / Overpricing / Referral | como o parceiro é remunerado |
| `parceiro_regra` | a regra textual (ex.: "0,10% do TPV de cartão") | documentação da remuneração |
| `parceiro_praca` | praça do parceiro | geografia do canal |

> Contas de **Ads** têm `invite_code` vazio, então os `parceiro_*` ficam nulos (correto: Ads não tem parceiro).

### 2.4 Safras e idade (ciclo de vida) — o coração da análise temporal

| Coluna | O que é | Racional |
|---|---|---|
| `mes_abertura` / `CD_SAFRA_AFILIACAO` | mês em que a conta **entrou em base** (texto / inteiro) | safra de **afiliação** |
| `mes_ativacao` / `CD_SAFRA_ATIVACAO` | mês da **1ª transação de cartão** (vazio se nunca vendeu) | safra de **ativação** |
| `M_AFILIACAO` | meses desde a afiliação = `CD_MES − CD_SAFRA_AFILIACAO` | posição no ciclo (M0 = mês de entrada) |
| `M_ATIVACAO` | meses desde a ativação; **NULL antes de ativar** | posição no ciclo pós-venda (M0 = mês da 1ª venda) |
| `ativou_alguma_vez` | True se a conta vendeu cartão em algum mês | separa quem nunca ativou |

> **M é 0-indexado**: M0 é o próprio mês de referência. "6º mês de ativação" = `M_ATIVACAO = 5`.
> **Censura**: a janela é abr–set/26. Safras antigas têm os primeiros meses fora da janela;
> safras limpas são afiliação ≥ 202604 e ativação ≥ 202605 (a de ativação 202604 é inflada).

### 2.5 Medidas de receita — como a receita líquida é montada

Fórmula (aba leia-me, implementada em `src/load.py`):
`receita_liquida = receita_bruta_cartao − custo_cartao + receita_pix − remuneracao_parceiro`

| Coluna | O que é | Como vem |
|---|---|---|
| `tpv_cartao` | volume de cartão no mês | base |
| `qtd_transacoes_cartao` | nº de transações de cartão | base (usado no ticket) |
| `pix_recebido` | Pix recebido no mês (R$) | base |
| `taxa_vigente_pct` | taxa de cartão **vigente naquele mês** | desfaz negociação: antes da vigência vale a `taxa_atual` (P2) |
| `tpv_isento` | TPV sem taxa pela taxa zero | 1os R$ 1.000 no mês de abertura, se taxa zero (P3) |
| `custo_pct` | custo do cartão: 1,00% (D1) ou 1,40% (D0) | leia-me (P1) |
| `receita_bruta_cartao` | `(tpv_cartao − tpv_isento) × taxa_vigente_pct / 100` | o que o cartão gera |
| `custo_cartao` | `tpv_cartao × custo_pct / 100` | custo do cartão (incide em todo o TPV) |
| `receita_pix` | `pix_recebido × taxa_pix_pct / 100` | receita de Pix |
| `remuneracao_parceiro` | rebate/overpricing (% do TPV) + referral fixo no 1º mês | aba parceiros (P4/P5) |
| `receita_liquida` | a fórmula acima | **métrica oficial de todo dimensionamento** |

> **Use `receita_liquida` direto** nas suas queries. Não recomponha da taxa — você teria
> que replicar todas as regras (negociação, taxa zero, remuneração) na mão.

### 2.6 Flags e métricas de conta

| Coluna | O que é | Racional |
|---|---|---|
| `ativo_mes` | True se `tpv_cartao > 0` | **ativação no Tap** (o produto é o cartão) |
| `base_ativa` | True se `(tpv_cartao + pix_recebido) > R$ 1` | **base viva** da carteira (qualquer movimento) |
| `ativa_so_pix` | True se `base_ativa` e **não** `ativo_mes` | recebe Pix mas não passa cartão → **alvo do cross-sell** |
| `ticket_medio_cartao` | `tpv_cartao / qtd_transacoes_cartao` | valor médio por transação |
| `antecipacao_proxy` | True se `liquidacao = D0` | proxy de "antecipação embutida" (recebe no mesmo dia) |
| `taxa_zero_encerrada` | True = já paga taxa cheia (ou nunca teve taxa zero); False = em carência | isenção "R$ 1.000 ou 30 dias" aplicada no M0 (P3); encerra no M1. False só nas 497 contas taxa-zero, no M0 |

---

## 3. Indicadores (definição + query + resultado esperado)

### Receita e volume por mês
Soma das medidas por `CD_MES`.
```sql
SELECT CD_MES, ROUND(SUM(tpv_cartao)) AS tpv, ROUND(SUM(receita_liquida)) AS receita_liquida
FROM cubo GROUP BY CD_MES ORDER BY CD_MES;
```
→ set/26: receita líquida **359.188**; TPV **35.890.198**.

### Take rate e margem
Take rate = receita bruta de cartão ÷ TPV de cartão. Margem/TPV = receita líquida ÷ TPV.
```sql
SELECT ROUND(100.0*SUM(receita_bruta_cartao)/SUM(tpv_cartao),2) AS take_rate_pct,
       ROUND(100.0*SUM(receita_liquida)/SUM(tpv_cartao),2)      AS margem_tpv_pct
FROM cubo WHERE CD_MES = 202609;
```
→ take rate ≈ **2,19%**, margem/TPV ≈ **1,00%** (margem fina).

### Base ativa e "ativa só Pix" por carteira
```sql
SELECT owner,
       COUNT(*) FILTER (WHERE (tpv_cartao+pix_recebido)>1)                   AS base_ativa,
       COUNT(*) FILTER (WHERE tpv_cartao>0)                                  AS ativa_cartao,
       COUNT(*) FILTER (WHERE (tpv_cartao+pix_recebido)>1 AND tpv_cartao=0)  AS ativa_so_pix
FROM cubo WHERE CD_MES = 202609 GROUP BY owner ORDER BY base_ativa DESC;
```
→ total base ativa **1.527**, ativa cartão **1.175**, só Pix **352** (os 352 do cross-sell).

### % de ativação por canal
```sql
SELECT canal, COUNT(*) AS contas,
       ROUND(100.0*COUNT(*) FILTER (WHERE tpv_cartao>0)/COUNT(*),1) AS ativacao_pct
FROM cubo WHERE CD_MES = 202609 GROUP BY canal ORDER BY ativacao_pct DESC;
```
→ Vendedor **76%**, Indicação 59%, Ads 58%, Parceiro **46%**.

### Ticket médio
```sql
SELECT segmento, ROUND(AVG(ticket_medio_cartao),0) AS ticket_medio
FROM cubo WHERE CD_MES = 202609 AND tpv_cartao>0 GROUP BY segmento ORDER BY ticket_medio DESC;
```

### Early churn — visão ATIVAÇÃO (ativou e parou no mês seguinte)
Conta cujo `M_ATIVACAO = 1` tem `tpv_cartao = 0`. Ver `sql/indicadores.sql` (bloco 4).
→ Indicação é o pior (13,5%); quem ativa é fiel (Parceiro 0%).

### Early churn — visão AFILIAÇÃO (não vendeu no mês seguinte à entrada)
`M_AFILIACAO = 1` com `tpv_cartao = 0`. Duas flags: **nunca ativou** × **ativou e parou**.
Ver `sql/indicadores.sql` (bloco 5).
→ Parceiro: 287 sem cartão no M1, quase todas "nunca ativou" (cadastro-farmado).

### Retenção por safra de ativação
% da safra que ainda transaciona a cada mês de vida. Ver `sql/temporais.sql` (R1).
→ ~90–96% de M1 a M4 — retenção alta.

### Curva de maturação (receita por idade de ativação)
Receita líquida média por conta ativa, por `M_ATIVACAO`. Ver `sql/temporais.sql` (R2).
→ M0 R$ 159 → M1 R$ 318 → M2 R$ 353 → M4 R$ 455 (a conta nova vale mais que o M0).

### Ativação acumulada por safra de afiliação
% das afiliadas que já venderam cartão até o mês M. Ver `sql/temporais.sql` (R3).
→ só **45–72%** ativam, e trava no M1 (janela curta de ativação).

### Contas com taxa abaixo do custo
```sql
SELECT COUNT(DISTINCT conta_id) AS contas_abaixo_do_custo
FROM cubo WHERE CD_MES = 202609 AND taxa_vigente_pct < custo_pct;
```
→ **23** contas, todas do canal Vendedor.

### Penetração de antecipação (proxy D0)
```sql
SELECT ROUND(100.0*COUNT(*) FILTER (WHERE antecipacao_proxy)/COUNT(*),1) AS pct_d0
FROM cubo WHERE CD_MES = 202609;
```
→ ~48% das contas em D0.

### Ritmo (novos por dia útil)
Velocidade da máquina de aquisição/ativação, neutralizando o tamanho do mês (divide por `dias_uteis_mes`). Queries completas em `sql/ritmo.sql`.
- **Produção** = afiliados/dia útil (`M_AFILIACAO = 0`).
- **Ativação** = ativados/dia útil (`M_ATIVACAO = 0`).
- **Ativação qualificada** = ativados que faturaram ≥ R$ 10k no mês da ativação, por dia útil.

```sql
SELECT owner, CD_MES,
       ROUND(COUNT(*) FILTER (WHERE M_ATIVACAO = 0) * 1.0 / MAX(dias_uteis_mes), 2) AS ativados_por_dia_util
FROM cubo WHERE owner <> 'sem owner' GROUP BY owner, CD_MES ORDER BY owner, CD_MES;
```
> **Premissas:** "faturou ≥ 10k" = TPV de cartão ≥ 10.000 no mês da ativação; média por vendedor da operação usa **3 vendedores** (A/B/C). No recorte por `owner` cada vendedor é 1, então é só novos ÷ dia útil.

### Conquista vs Carteira (novos × base viva)
Duas leituras diferentes do mesmo mês (queries completas em `sql/conquista_carteira.sql`):
- **Conquista** = o que é **novo** no mês: afiliou agora (`M_AFILIACAO = 0`) ou vendeu pela 1ª vez agora (`M_ATIVACAO = 0`).
- **Carteira** = **tudo que está vivo** no mês = **novos + legado** (base ativa em qualquer idade).
- A conquista está **dentro** da carteira; a carteira é sempre maior.

Conquista por ativação (1ª venda no mês):
```sql
SELECT CD_MES, COUNT(*) AS ativacoes_novas
FROM cubo WHERE M_ATIVACAO = 0 GROUP BY CD_MES ORDER BY CD_MES;
```

A identidade carteira = novos + legado:
```sql
SELECT CD_MES,
       COUNT(*) FILTER (WHERE M_ATIVACAO = 0)                AS novos,
       COUNT(*) FILTER (WHERE ativo_mes AND M_ATIVACAO >= 1) AS legado,
       COUNT(*) FILTER (WHERE ativo_mes)                     AS carteira_ativa_cartao
FROM cubo GROUP BY CD_MES ORDER BY CD_MES;
```
→ set/26: **141 novos + 1.034 legado = 1.175** (carteira ativa no cartão). A base ativa da carteira
(cartão + Pix) é **1.527** — ainda maior, pela diferença dos 352 "só Pix".

> **Racional:** o resultado de um mês muda conforme a lente. "Conquista" mede a máquina de
> aquisição/ativação (ritmo de novos); "carteira" mede a base inteira que gera receita. Não
> confunda os dois num KPI — conquista é subconjunto da carteira.

---

## 4. Convenções e pegadinhas

- **`M` é 0-indexado:** M0 = mês de referência. "6º mês" = `M = 5`.
- **`M_ATIVACAO` é NULL antes de ativar** (não negativo). Filtre `M_ATIVACAO IS NOT NULL` para cohort de ativação.
- **Censura de safra:** use afiliação ≥ 202604 e ativação ≥ 202605 para cohort/early churn limpos.
- **`receita_liquida` já está pronta** (regras P1–P5 aplicadas); não recompute da taxa.
- **`ativo_mes` (cartão)** ≠ **`base_ativa` (cartão+Pix)**: a diferença é o `ativa_so_pix` (cross-sell).
- **Ads** tem `invite_code` e `parceiro_*` nulos — é esperado.
- A base é **mensal**: early churn/ritmo são desenhados para a cadência semanal, mas rodam sobre meses no MVP.
