import sqlite3
db = r"C:\Users\midas\AGENT\data\databases\coordinates.db"
conn = sqlite3.connect(db)
tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
with open(r"C:\Users\midas\AGENT\_db_tables.txt", "w") as f:
    f.write("Tables: " + ", ".join(tables) + "\n\n")

if "experiment_runs" in tables:
    cols = conn.execute("PRAGMA table_info(experiment_runs)").fetchall()
    f2 = open(r"C:\Users\midas\AGENT\_exp_cols.txt", "w")
    for c in cols:
        f2.write(f"{c[1]} {c[2]}\n")
    f2.close()
    rows = conn.execute("SELECT * FROM experiment_runs LIMIT 3").fetchall()
    f3 = open(r"C:\Users\midas\AGENT\_exp_rows.txt", "w")
    for r in rows:
        f3.write(str({cols[i][1]: r[i] for i in range(len(r))}) + "\n")
    f3.close()
else:
    with open(r"C:\Users\midas\AGENT\_db_tables.txt", "a") as f:
        f.write("NO experiment_runs table\n")
        # Show first few tables with row counts
        for t in tables[:10]:
            cnt = conn.execute(f"SELECT COUNT(*) FROM [{t}]").fetchone()[0]
            f.write(f"  {t}: {cnt} rows\n")
conn.close()
print("Done")
