"""Roda as queries de um arquivo .sql sobre o cubo, usando DuckDB.

Por que DuckDB: le o CSV do cubo direto, fala um SQL analitico parecido com o do
warehouse (Snowflake/BigQuery) e instala so com pip, sem dependencia de sistema.

Como usar:
    python src/run_sql.py                         # roda sql/indicadores.sql (padrao)
    python src/run_sql.py sql/temporais.sql       # roda outro arquivo
    python src/run_sql.py sql/conquista_carteira.sql
"""
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
CUBO_CSV = ROOT / "outputs" / "tabelas" / "cube_conta_mes.csv"
SQL_PADRAO = ROOT / "sql" / "indicadores.sql"


def main(sql_path=None):
    # O cubo precisa existir (gerado por src/cube.py).
    if not CUBO_CSV.exists():
        raise FileNotFoundError(f"cubo nao encontrado: {CUBO_CSV}. Rode antes: python src/cube.py")

    sql_file = Path(sql_path) if sql_path else SQL_PADRAO

    con = duckdb.connect()
    con.execute(f"CREATE VIEW cubo AS SELECT * FROM read_csv_auto('{CUBO_CSV.as_posix()}')")

    # Separo as queries pelo marcador "-- ####" (e nao por ';', que aparece dentro
    # de comentarios). O 1o pedaco e o cabecalho do arquivo e e descartado.
    pedacos = sql_file.read_text(encoding="utf-8").split("-- ####")[1:]
    for pedaco in pedacos:
        titulo = pedaco.splitlines()[0].strip()          # 1a linha = titulo da query
        bloco = "-- ####" + pedaco                        # devolve o marcador (vira comentario)
        print("\n" + "=" * 90)
        print(f"### {titulo}")
        print("=" * 90)
        print(con.execute(bloco).df().to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
