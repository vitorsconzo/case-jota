-- ===========================================================================
-- CONQUISTA vs CARTEIRA — duas leituras diferentes do mesmo mês.
--
--   CONQUISTA = o que e NOVO no mes:
--       - por afiliacao: entrou agora   -> M_AFILIACAO = 0
--       - por ativacao:  vendeu agora    -> M_ATIVACAO  = 0
--   CARTEIRA  = tudo que esta VIVO no mes = novos + legado (base ativa, qualquer idade).
--
-- A conquista esta DENTRO da carteira; a carteira e sempre maior. Logo, o
-- "resultado do mes" para conquista != para carteira.
-- Lembrete: base ativa = (tpv_cartao + pix_recebido) > R$ 1; ativo no cartao = tpv_cartao > 0.
-- ===========================================================================


-- #### C1. CONQUISTA por AFILIACAO por mes (clientes que ENTRARAM naquele mes)
-- M_AFILIACAO = 0 isola quem abriu a conta no proprio mes observado.
SELECT
    CD_MES,
    COUNT(*)                                AS afiliados_novos,
    COUNT(*) FILTER (WHERE tpv_cartao > 0)  AS ja_venderam_no_mes,
    ROUND(SUM(receita_liquida))             AS receita_dos_novos
FROM cubo
WHERE M_AFILIACAO = 0
GROUP BY CD_MES
ORDER BY CD_MES;


-- #### C2. CONQUISTA por ATIVACAO por mes (clientes que FIZERAM A 1a VENDA no mes)
-- M_ATIVACAO = 0 isola quem ativou no proprio mes. (202604 vem inflada: ver censura.)
SELECT
    CD_MES,
    COUNT(*)                     AS ativacoes_novas,
    ROUND(SUM(receita_liquida))  AS receita_das_ativacoes
FROM cubo
WHERE M_ATIVACAO = 0
GROUP BY CD_MES
ORDER BY CD_MES;


-- #### C3. CARTEIRA por mes (base ativa total = novos + legado)
-- Sem filtro de idade: conta todo mundo vivo no mes. Receita = total do mes.
SELECT
    CD_MES,
    COUNT(*) FILTER (WHERE base_ativa)  AS base_ativa_carteira,
    COUNT(*) FILTER (WHERE ativo_mes)   AS ativa_no_cartao,
    ROUND(SUM(receita_liquida))         AS receita_carteira
FROM cubo
GROUP BY CD_MES
ORDER BY CD_MES;


-- #### C4. A RELACAO: carteira ativa no cartao = novos + legado; com Pix fica maior
-- novos = ativaram no mes (M_ATIVACAO=0); legado = ativos que ja tinham ativado antes (M_ATIVACAO>=1).
-- novos + legado = carteira ativa no cartao.
-- O "so Pix" NUNCA ativou cartao (M_ATIVACAO nulo), entao fica FORA de novos/legado:
--   carteira_ativa_cartao + so_pix = base_ativa_total.
SELECT
    CD_MES,
    COUNT(*) FILTER (WHERE M_ATIVACAO = 0)                  AS novos,
    COUNT(*) FILTER (WHERE ativo_mes AND M_ATIVACAO >= 1)   AS legado,
    COUNT(*) FILTER (WHERE ativo_mes)                       AS carteira_ativa_cartao,
    COUNT(*) FILTER (WHERE ativa_so_pix)                    AS so_pix,
    COUNT(*) FILTER (WHERE base_ativa)                      AS base_ativa_total
FROM cubo
GROUP BY CD_MES
ORDER BY CD_MES;


-- #### C5. Conquista vs carteira POR CARTEIRA (owner), no mes de referencia (set/26)
-- Mostra, por vendedor: quantos conquistou (ativacao no mes) x legado x base ativa total.
SELECT
    owner,
    COUNT(*) FILTER (WHERE M_ATIVACAO = 0)                 AS conquista_ativacao,
    COUNT(*) FILTER (WHERE ativo_mes AND M_ATIVACAO >= 1)  AS legado_ativo,
    COUNT(*) FILTER (WHERE base_ativa)                     AS base_ativa_carteira
FROM cubo
WHERE CD_MES = 202609
GROUP BY owner
ORDER BY base_ativa_carteira DESC;
