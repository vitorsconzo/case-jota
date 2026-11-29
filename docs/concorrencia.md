# Concorrência — tap to pay nos segmentos priorizados

> Taxas públicas consultadas em **28/11/2026** (páginas oficiais e comparadores). Mudam com frequência e variam por
> faturamento, bandeira e prazo: servem para **ordem de grandeza**, não para cotação. Segmentos priorizados = as
> **listas quentes** do diagnóstico (alimentação fora do lar, mercearia, saúde, material de construção, serviços auto).

## 1. O que a base mostra (evidência própria)

As negociações da base (`negociacoes`, 114 pedidos de mai–set/26) trazem o **concorrente citado pelo cliente** e a taxa dele:

| Concorrente citado | Pedidos | % aprovados | Taxa atual Jota (mediana) | Taxa do concorrente (mediana) | Gap |
|---|---|---|---|---|---|
| **InfinitePay** | **39** | 67% | 2,40% | 1,89% | 0,52 pp |
| Stone/Ton | 32 | 50% | 2,45% | 2,05% | 0,48 pp |
| Mercado Pago | 17 | 41% | 2,44% | 2,05% | 0,46 pp |
| PagBank | 15 | 60% | 2,42% | 1,93% | 0,48 pp |
| Cielo | 11 | 73% | 2,36% | 1,75% | 0,54 pp |

- **Recusar custa caro:** quando o desconto é **recusado**, o TPV de cartão da conta em set/26 fica em **37%** do nível do
  mês do pedido (mediana); quando é **aprovado**, fica em **108%**. Recusas com InfinitePay citada caem para **28%**.
- **A política hoje está invertida:** com pedidos parecidos (~0,4 pp), a conta **aprovada** típica rendia **R$ 78/mês** no
  pedido e a **recusada R$ 434/mês**; entre as contas de ≥ R$ 300/mês, **19 recusadas × 6 aprovadas**. As recusas custaram
  **~R$ 22 mil/mês** de receita líquida (set × mês do pedido). E **metade das aprovadas (32 de 66) perdeu receita mesmo com o
  desconto**: o **desconto sem retorno** custa ~R$ 1,8 mil/mês. Detalhe: `examples/diagnostico.ipynb`, slide 22e.
- O gap é parecido entre concorrentes (~0,5 pp sobre uma taxa média ponderada de ~2,4%): a disputa é de **preço no
  cartão**, e **InfinitePay** é a ameaça mais frequente.
- `maquininha_anterior` (contas): InfinitePay 407 · Stone/Ton 359 · PagBank 269 · Mercado Pago 247 · Cielo 124 · SumUp
  100 · nenhuma 241. A conversão é parecida entre origens (52–66%): **trocar de maquininha não é o bloqueio**.

*Taxas da base (`taxa_cartao_pct`) são uma **média ponderada** de débito, crédito e parcelado — não comparáveis 1:1
com as tabelas por modalidade abaixo. A comparação justa é a da tabela acima (taxa do concorrente citada na negociação).*

## 2. Tabela pública (tap to pay / celular como maquininha)

| | Produto | Débito | Crédito à vista | Recebimento | Canal | Proposta |
|---|---|---|---|---|---|---|
| **InfinitePay** | InfiniteTap | 1,37% (até R$ 20k/mês) → 0,75% (> R$ 80k) | 3,15% → 2,69% | 1 dia útil; "na hora" com antecipação | digital + indicação | taxa progressiva por faturamento; Pix grátis; conta + app |
| **Stone / Ton** | TapTon | 0,57–2,06% (por plano) | 3,05–4,27% | por plano | Ton: digital/indicação (micro) · Stone: atendimento local (PME) | Ton = preço de entrada; Stone = atendimento |
| **PagBank** | Tap On | ~0,88% (comparador) | — (maquininha na hora: 4,99%) | na hora ou prazo | digital + varejo | banco completo; sem aluguel |
| **Mercado Pago** | Tap (Point Tap) | 0,89% na hora | 3,09% na hora | em segundos | digital + ecossistema Mercado Livre | recebimento imediato; crédito |
| **Jota · Fala Tap** | Fala Tap | — | — | D1 ou D0 | vendedor de campo + **parceiros** (associações, cooperativas) + indicação + Ads | **WhatsApp + IA** (Pix e pagamentos por texto/áudio no WhatsApp); Pix grátis na maioria das contas (93% do volume) |

Base do Fala Tap (média ponderada da tabela, set/26, contas ativas): **D1** Bronze 2,39% · Prata 2,10% · Ouro 1,90% ·
Platinum 1,70% — **D0** Bronze 2,89% · Prata 2,59% · Ouro 2,39% · Platinum 2,21%.

## 3. Onde o Jota ganha (e onde não)

- **Não ganha em preço de lista:** InfinitePay e Mercado Pago anunciam débito < 1% e crédito ~3% com recebimento rápido; o
  cliente cita taxas ~0,5 pp abaixo da nossa. Brigar só por preço é corrida para o fundo — e a Op E (reprecificar quem está
  **abaixo** da curva) mostra que o problema também é desconto sem critério, não só preço alto.
- **Ganha no canal:** os concorrentes são majoritariamente digitais; o Jota tem **parceiros com relação de confiança**
  (associações e cooperativas) e vendedor de campo. Na base, o parceiro **condicional** (JOTA10) e o modelo de **Alagoas**
  (ABRASELAL + vendedor) ativam bem nos segmentos quentes — é onde a escala do concorrente digital não chega.
- **Ganha no produto:** o comerciante já **recebe Pix no Jota pelo WhatsApp** (352 contas só-Pix na base). Vender o Tap para
  quem já está dentro é cross-sell com custo de aquisição ~zero — nenhum concorrente tem essa porta de entrada.
- **Política de preço sugerida:** em vez de recusar e perder (37%) ou aprovar sem critério, **alçada por tamanho de conta, com
  contrapartida**: igualar até o gap citado (~0,5 pp) só para conta com TPV acima de um piso e mix de cartão alto, condicionado a volume;
  fora disso, oferecer **D0/benefício de produto** em vez de taxa. Medir com holdout (a máquina já faz isso).

## Fontes (acesso em 28/11/2026)

- InfinitePay — [taxas oficiais](https://infinitepay.io/taxas), [tabela](https://www.infinitepay.io/.well-known/taxas.md), [InfiniteTap](https://www.infinitepay.io/lp/tap-3)
- Ton / Stone — [TapTon (comparador)](https://www.calculadoradetaxas.com.br/ton/tapton), [Stone × Ton](https://www.calculadoradetaxas.com.br/marcas/stone-vs-ton)
- PagBank — [taxas da maquininha (blog oficial)](https://blog.pagbank.com.br/taxa-de-maquininha-pagbank-confira-os-valores-para-debito-credito-e-compras-parceladas), [Tap On (comparador)](https://www.calculadoradetaxas.com.br/pagbank)
- Mercado Pago — [taxas do Point Tap (blog oficial)](https://www.mercadopago.com.br/blog/taxas-para-cobrar-com-point-tap)
- Jota — [Startups: banco no WhatsApp](https://startups.com.br/negocios/rodada-de-investimento/jota-capta-us-89m-para-levar-banco-no-whatsapp-a-pmes/), [Fast Company: pagamento por áudio](https://fastcompanybrasil.com/money/como-a-ia-mudou-o-pix-agora-tem-pagamento-por-audio-no-whatsapp/), [Finsiders: hub financeiro no WhatsApp](https://finsidersbrasil.com.br/inovacao/com-infraestrutura-da-celcoin-jota-faz-do-whatsapp-um-hub-financeiro-inteligente/)
