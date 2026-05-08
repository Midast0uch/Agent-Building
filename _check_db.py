import sqlite3, os

db = r"C:\Users\midas\AGENT\data\coordinates.db"
if os.path.exists(db):
    conn = sqlite3.connect(db)
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    with open(r"C:\Users\midas\AGENT\_db_tables.txt", "w") as f:
        f.write("\n".join(tables))
    
    if "experiment_runs" in tables:
        cols = conn.execute("PRAGMA table_info(experiment_runs)").fetchall()
        with open(r"C:\Users\midas\AGENT\_exp_cols.txt", "w") as f:
            for c in cols:
                f.write(f"{c[1]} {c[2]}\n")
        rows = conn.execute("SELECT * FROM experiment_runs LIMIT 3").fetchall()
        with open(r"C:\Users\midas\AGENT\_exp_rows.txt", "w") as f:
            for r in rows:
                f.write(str(r) + "\n")
    conn.close()
    print("Done")
else:
    print("DB not found")
