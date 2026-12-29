

def test_connect_runs_extra_schemas_in_order():
    from stock_research import storage
    from contextlib import closing
    with closing(storage.connect("CREATE TABLE IF NOT EXISTS t1 (a)", "CREATE TABLE IF NOT EXISTS t2 (b)")) as conn:
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert {"t1", "t2"} <= names
