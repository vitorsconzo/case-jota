-- ===========================================================================
-- Receitas de queries TEMPORAIS do cubo — pontos de partida para estudo.
--
-- A graca do cubo e ter dois ancoras de tempo:
--   * fixar CD_MES + M_*  -> "no mes X, quem esta no k-esimo mes de vida";
--   * fixar CD_SAFRA_* e variar M_*  -> seguir UMA safra ao longo da vida.
--
-- Lembretes: M e 0-indexado (M0 = mes da ativacao/afiliacao); M_ATIVACAO e NULL
-- antes de ativar. Safras limpas (M0 dentro da janela abr-set): afiliacao >= 202604,
-- ativacao >= 202605 (a safra de ativacao 202604 e inflada por quem ja vendia antes).
-- ===========================================================================


-- #### R1. Retencao por safra de ATIVACAO (% da safra que ainda transaciona a cada mes)
-- tamanho = quantas contas a safra tinha no M0; retencao = transacionando(M) / tamanho.
WITH tamanho_safra AS (
    SELECT CD_SAFRA_ATIVACAO, COUNT(DISTINCT conta_id) AS contas_safra
    FROM cubo
    WHERE M_ATIVACAO = 0
    GROUP BY CD_SAFRA_ATIVACAO
)
SELECT
    c.CD_SAFRA_ATIVACAO,
    c.M_ATIVACAO,
    t.contas_safra,
    COUNT(*) FILTER (WHERE c.tpv_cartao > 0) AS transacionando,
    ROUND(100.0 * COUNT(*) FILTER (WHERE c.tpv_cartao > 0) / t.contas_safra, 1) AS retencao_pct
FROM cubo c
JOIN tamanho_safra t USING (CD_SAFRA_ATIVACAO)
WHERE c.CD_SAFRA_ATIVACAO >= 202605      -- so safras limpas
  AND c.M_ATIVACAO IS NOT NULL           -- ignora meses anteriores a ativacao
GROUP BY c.CD_SAFRA_ATIVACAO, c.M_ATIVACAO, t.contas_safra
ORDER BY c.CD_SAFRA_ATIVACAO, c.M_ATIVACAO;


-- #### R2. Receita liquida por IDADE de ativacao (ciclo de vida medio, safras limpas)
-- Junta todas as safras limpas e olha a receita por mes de vida: a "curva de maturacao".
SELECT
    M_ATIVACAO,
    COUNT(*) FILTER (WHERE tpv_cartao > 0)                      AS contas_ativas,
    ROUND(SUM(receita_liquida))                                 AS receita_liquida,
    ROUND(AVG(receita_liquida) FILTER (WHERE tpv_cartao > 0), 1) AS receita_media_ativa
FROM cubo
WHERE CD_SAFRA_ATIVACAO >= 202605
  AND M_ATIVACAO IS NOT NULL
GROUP BY M_ATIVACAO
ORDER BY M_ATIVACAO;


-- #### R3. Curva de ATIVACAO por safra de afiliacao (% que ja vendeu cartao ate o mes M)
-- Acumulado: conta ja ativou se tem safra de ativacao e ela e <= o mes observado.
WITH tamanho_safra AS (
    SELECT CD_SAFRA_AFILIACAO, COUNT(DISTINCT conta_id) AS contas_safra
    FROM cubo
    WHERE M_AFILIACAO = 0
    GROUP BY CD_SAFRA_AFILIACAO
)
SELECT
    c.CD_SAFRA_AFILIACAO,
    c.M_AFILIACAO,
    t.contas_safra,
    COUNT(*) FILTER (
        WHERE c.CD_SAFRA_ATIVACAO IS NOT NULL AND c.CD_SAFRA_ATIVACAO <= c.CD_MES
    ) AS ja_ativaram,
    ROUND(100.0 * COUNT(*) FILTER (
        WHERE c.CD_SAFRA_ATIVACAO IS NOT NULL AND c.CD_SAFRA_ATIVACAO <= c.CD_MES
    ) / t.contas_safra, 1) AS ativacao_acumulada_pct
FROM cubo c
JOIN tamanho_safra t USING (CD_SAFRA_AFILIACAO)
WHERE c.CD_SAFRA_AFILIACAO >= 202604      -- safras limpas de afiliacao
GROUP BY c.CD_SAFRA_AFILIACAO, c.M_AFILIACAO, t.contas_safra
ORDER BY c.CD_SAFRA_AFILIACAO, c.M_AFILIACAO;
