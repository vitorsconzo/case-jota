-- ===========================================================================
-- Indicadores do Fala Tap em SQL, direto do cubo (uma linha por conta x mes).
--
-- Aqui "cubo" e a tabela cube_conta_mes.csv. O runner src/run_sql.py cria a
-- view com:
--     CREATE VIEW cubo AS SELECT * FROM read_csv_auto('outputs/tabelas/cube_conta_mes.csv');
-- No CLI do DuckDB da para fazer o mesmo, ou consultar o CSV direto:
--     SELECT * FROM 'outputs/tabelas/cube_conta_mes.csv' LIMIT 5;
--
-- Convencoes do cubo (ver src/cube.py):
--   CD_MES = mes observado (YYYYMM)     | CD_SAFRA_AFILIACAO / CD_SAFRA_ATIVACAO = safras
--   M_AFILIACAO = CD_MES - safra afil.  | M_ATIVACAO = CD_MES - safra ativ. (NULL antes de ativar)
--   ativo (cartao)  = tpv_cartao > 0    | base ativa = (tpv_cartao + pix_recebido) > 1
--
-- Cada bloco termina em ';'. Os numeros batem com o Python (load.py / cube.py).
-- ===========================================================================


-- #### 1. Receita e volume por mes  (reproduz load.py: abr 151.864 -> set 359.188)
SELECT
    CD_MES,
    ROUND(SUM(tpv_cartao))      AS tpv_cartao,
    ROUND(SUM(pix_recebido))    AS pix_recebido,
    ROUND(SUM(receita_liquida)) AS receita_liquida
FROM cubo
GROUP BY CD_MES
ORDER BY CD_MES;


-- #### 2. Base ativa por carteira (owner) em set/26  (total base ativa = 1.527; so Pix = 352)
-- FILTER (WHERE ...) conta so as linhas que batem a condicao: e o jeito limpo de
-- ter varios recortes de contagem numa tacada.
SELECT
    owner,
    COUNT(*) FILTER (WHERE (tpv_cartao + pix_recebido) > 1)                  AS base_ativa,
    COUNT(*) FILTER (WHERE tpv_cartao > 0)                                   AS ativa_cartao,
    COUNT(*) FILTER (WHERE (tpv_cartao + pix_recebido) > 1 AND tpv_cartao = 0) AS ativa_so_pix
FROM cubo
WHERE CD_MES = 202609
GROUP BY owner
ORDER BY base_ativa DESC;


-- #### 3. % de ativacao de cartao por canal em set/26  (Vendedor 76% ... Parceiro 46%)
SELECT
    canal,
    COUNT(*)                                AS contas,
    COUNT(*) FILTER (WHERE tpv_cartao > 0)  AS ativas_cartao,
    ROUND(100.0 * COUNT(*) FILTER (WHERE tpv_cartao > 0) / COUNT(*), 1) AS ativacao_pct
FROM cubo
WHERE CD_MES = 202609
GROUP BY canal
ORDER BY ativacao_pct DESC;


-- #### 4. Early churn - VISAO ATIVACAO  (ativou e parou no mes seguinte)
-- Regra: conta cujo M_ATIVACAO = 1 tem tpv_cartao = 0 (parou logo apos a 1a venda).
-- Safras limpas: 202605..202608 (a 202604 e inflada por quem ja vendia antes de abril).
WITH ativacao AS (                 -- 1 linha por conta: o mes em que ela ativou (M_ATIVACAO = 0)
    SELECT conta_id, canal, owner, invite_code
    FROM cubo
    WHERE M_ATIVACAO = 0
      AND CD_SAFRA_ATIVACAO BETWEEN 202605 AND 202608
),
mes_seguinte AS (                  -- o M1 de cada conta (mes seguinte a ativacao)
    SELECT conta_id, tpv_cartao AS tpv_m1
    FROM cubo
    WHERE M_ATIVACAO = 1
)
SELECT
    a.canal,
    COUNT(*)                                                   AS ativadas,
    SUM(CASE WHEN COALESCE(m.tpv_m1, 0) = 0 THEN 1 ELSE 0 END) AS early_churn,
    ROUND(100.0 * SUM(CASE WHEN COALESCE(m.tpv_m1, 0) = 0 THEN 1 ELSE 0 END) / COUNT(*), 1) AS early_churn_pct
FROM ativacao a
LEFT JOIN mes_seguinte m USING (conta_id)
GROUP BY a.canal
ORDER BY early_churn_pct DESC;


-- #### 5. Early churn - VISAO AFILIACAO  (nao transacionou no mes seguinte a entrada)
-- Duas flags: "nunca ativou" (nunca vendeu cartao) x "ativou e parou" (vendeu em algum mes).
-- Safras limpas: 202604..202608 (abril ja e gente genuinamente nova na afiliacao).
WITH afiliacao AS (                -- M0 de afiliacao: 1 linha por conta
    SELECT conta_id, canal, CD_SAFRA_ATIVACAO
    FROM cubo
    WHERE M_AFILIACAO = 0
      AND CD_SAFRA_AFILIACAO BETWEEN 202604 AND 202608
),
mes_seguinte AS (                  -- M1 de afiliacao
    SELECT conta_id, tpv_cartao AS tpv_m1
    FROM cubo
    WHERE M_AFILIACAO = 1
)
SELECT
    a.canal,
    COUNT(*)                                                                                 AS afiliadas,
    SUM(CASE WHEN COALESCE(m.tpv_m1,0)=0 THEN 1 ELSE 0 END)                                   AS sem_cartao_no_m1,
    SUM(CASE WHEN COALESCE(m.tpv_m1,0)=0 AND a.CD_SAFRA_ATIVACAO IS NULL     THEN 1 ELSE 0 END) AS nunca_ativou,
    SUM(CASE WHEN COALESCE(m.tpv_m1,0)=0 AND a.CD_SAFRA_ATIVACAO IS NOT NULL THEN 1 ELSE 0 END) AS ativou_e_parou
FROM afiliacao a
LEFT JOIN mes_seguinte m USING (conta_id)
GROUP BY a.canal
ORDER BY afiliadas DESC;


-- #### 6. Cohort de ativacao por safra de afiliacao (reproduz a matriz do cube.py)
-- Formato longo (safra x M), mais legivel em SQL. Para a matriz larga, o DuckDB
-- tem PIVOT: PIVOT cubo ON M_AFILIACAO USING COUNT(DISTINCT conta_id) ...
SELECT
    CD_SAFRA_AFILIACAO,
    M_AFILIACAO,
    COUNT(DISTINCT conta_id) FILTER (WHERE tpv_cartao > 0) AS contas_ativas
FROM cubo
WHERE CD_SAFRA_AFILIACAO >= 202604      -- safras limpas (M0 dentro da janela abr-set)
GROUP BY CD_SAFRA_AFILIACAO, M_AFILIACAO
ORDER BY CD_SAFRA_AFILIACAO, M_AFILIACAO;
