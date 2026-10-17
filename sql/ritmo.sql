-- ===========================================================================
-- RITMO — novos por DIA UTIL (e, quando faz sentido, por vendedor).
--
-- Ideia: medir a velocidade da maquina de aquisicao/ativacao, neutralizando o
-- tamanho do mes (fev tem menos dia util que mar). Por isso dividimos pelos
-- dias uteis (coluna dias_uteis_mes, premissa P10).
--
--   Producao            = novos AFILIADOS no mes  (M_AFILIACAO = 0)
--   Ativacao            = novos ATIVADOS  no mes  (M_ATIVACAO  = 0)
--   Ativacao qualificada= ativados que faturaram >= R$ 10.000 no mes da ativacao
--
-- PREMISSAS a confirmar:
--   (1) "faturou >= 10k" = TPV de cartao >= 10.000 no mes da ativacao.
--   (2) nº de vendedores = 3 (A, B, C) para a media por vendedor da operacao.
--       No recorte POR owner cada vendedor e 1, entao e so novos / dia util.
-- ===========================================================================


-- #### R-PROD. Ritmo de PRODUCAO por vendedor (afiliados por dia util)
SELECT
    owner,
    CD_MES,
    COUNT(*) FILTER (WHERE M_AFILIACAO = 0)                                      AS novos_afiliados,
    MAX(dias_uteis_mes)                                                          AS dias_uteis,
    ROUND(COUNT(*) FILTER (WHERE M_AFILIACAO = 0) * 1.0 / MAX(dias_uteis_mes), 2) AS afiliados_por_dia_util
FROM cubo
WHERE owner <> 'sem owner'          -- sem owner nao e vendedor
GROUP BY owner, CD_MES
ORDER BY owner, CD_MES;


-- #### R-ATIV. Ritmo de ATIVACAO por vendedor (ativados por dia util)
SELECT
    owner,
    CD_MES,
    COUNT(*) FILTER (WHERE M_ATIVACAO = 0)                                      AS novos_ativados,
    MAX(dias_uteis_mes)                                                         AS dias_uteis,
    ROUND(COUNT(*) FILTER (WHERE M_ATIVACAO = 0) * 1.0 / MAX(dias_uteis_mes), 2) AS ativados_por_dia_util
FROM cubo
WHERE owner <> 'sem owner'
GROUP BY owner, CD_MES
ORDER BY owner, CD_MES;


-- #### R-QUAL. Ritmo de ATIVACAO QUALIFICADA por vendedor (ativou e faturou >= 10k)
SELECT
    owner,
    CD_MES,
    COUNT(*) FILTER (WHERE M_ATIVACAO = 0 AND tpv_cartao >= 10000)                    AS novos_qualificados,
    MAX(dias_uteis_mes)                                                              AS dias_uteis,
    ROUND(COUNT(*) FILTER (WHERE M_ATIVACAO = 0 AND tpv_cartao >= 10000) * 1.0
          / MAX(dias_uteis_mes), 2)                                                  AS qualificados_por_dia_util
FROM cubo
WHERE owner <> 'sem owner'
GROUP BY owner, CD_MES
ORDER BY owner, CD_MES;


-- #### R-MEDIA. Ritmo de ativacao MEDIO por vendedor da operacao (canal Vendedor / 3)
-- Aqui entra o "/ nº de vendedores" da sua definicao (premissa: 3 vendedores).
SELECT
    CD_MES,
    COUNT(*) FILTER (WHERE canal = 'Vendedor' AND M_ATIVACAO = 0)                       AS ativados_canal_vendedor,
    MAX(dias_uteis_mes)                                                                 AS dias_uteis,
    ROUND(COUNT(*) FILTER (WHERE canal = 'Vendedor' AND M_ATIVACAO = 0) * 1.0
          / MAX(dias_uteis_mes) / 3, 2)                                                 AS ativados_por_dia_por_vendedor
FROM cubo
GROUP BY CD_MES
ORDER BY CD_MES;
