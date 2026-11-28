"""Mini-biblioteca para estudar o cubo misturando SQL e Python.

Fluxo (igual ao da lib de Oracle que voce descreveu): escreve a query numa
string e ja recebe um DataFrame pandas na linha seguinte.

    from db import q

    df = q('''
        SELECT CD_MES, COUNT(conta_id) AS contas
        FROM cubo
        WHERE CD_MES = 202609 AND M_ATIVACAO = 5
        GROUP BY CD_MES
    ''')
    df.head()            # ja e um DataFrame; da para seguir em pandas

A view 'cubo' aponta para outputs/tabelas/cube_conta_mes.csv (gerado por cube.py).
A conexao e unica e fica aberta, entao a view vale para todas as chamadas de q().
"""
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
CUBO_CSV = ROOT / "outputs" / "tabelas" / "cube_conta_mes.csv"

# Uma conexao DuckDB so, reaproveitada entre as chamadas.
_con = duckdb.connect()
_con.execute(f"CREATE VIEW cubo AS SELECT * FROM read_csv_auto('{CUBO_CSV.as_posix()}')")


def q(query):
    """Roda a query SQL sobre o cubo e devolve um DataFrame pandas."""
    return _con.execute(query).df()


def recortar(ate_mes=None):
    """Redefine a view 'cubo' como a base vista em `ate_mes` (YYYYMM): só meses <= ate_mes e sem
    olhar o futuro (a ativação depois do corte some). Sem argumento, volta ao cubo inteiro.
    Usado pelo agente (src/agente.py) para rodar o ciclo mês a mês (replay)."""
    src = f"read_csv_auto('{CUBO_CSV.as_posix()}')"
    if ate_mes is None:
        _con.execute(f"CREATE OR REPLACE VIEW cubo AS SELECT * FROM {src}")
        return
    m = int(ate_mes)
    _con.execute(f"""
        CREATE OR REPLACE VIEW cubo AS
        SELECT * REPLACE (
            CASE WHEN CD_SAFRA_ATIVACAO <= {m} THEN CD_SAFRA_ATIVACAO END AS CD_SAFRA_ATIVACAO,
            CASE WHEN CD_SAFRA_ATIVACAO <= {m} THEN mes_ativacao END      AS mes_ativacao,
            COALESCE(CD_SAFRA_ATIVACAO <= {m}, FALSE)                    AS ativou_alguma_vez)
        FROM {src} WHERE CD_MES <= {m}""")
