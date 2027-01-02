

def test_connect_runs_extra_schemas_in_order():
    from stock_research import storage
    from contextlib import closing
    with closing(storage.connect("CREATE TABLE IF NOT EXISTS t1 (a)", "CREATE TABLE IF NOT EXISTS t2 (b)")) as conn:
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert {"t1", "t2"} <= names


def test_wal_mode_is_on_for_both_databases_and_readers_do_not_wait_for_a_writer():
    import sqlite3
    from stock_research import config, storage
    storage.enable_wal()
    for path in (config.RESEARCH_DB, config.DB_PATH):
        with sqlite3.connect(path) as c:
            assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    w = sqlite3.connect(config.RESEARCH_DB, isolation_level=None)
    w.execute("CREATE TABLE IF NOT EXISTS t (x)")
    w.execute("BEGIN IMMEDIATE")                                  # a writer holds the database
    w.execute("INSERT INTO t VALUES (1)")
    r = sqlite3.connect(config.RESEARCH_DB, timeout=0.1)
    assert r.execute("SELECT count(*) FROM t").fetchone()[0] == 0   # old mode: 'database is locked' is possible here
    w.execute("COMMIT")
    r.close(), w.close()
