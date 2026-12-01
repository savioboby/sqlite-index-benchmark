import os
import sqlite3
import time

DB_NAME = "university.db"
RUNS = 5

QUERIES = [
    (
        "Q1: Exact Name Lookup",
        "SELECT * FROM students WHERE name = ?",
        ("Student_75000",),
    ),
    (
        "Q2: Dept + CGPA Range",
        "SELECT COUNT(*) FROM students WHERE department = ? AND cgpa >= ?",
        ("CS", 9.5),
    ),
    (
        "Q3: Foreign-Key Join",
        """
        SELECT s.name, e.course_code, e.grade_point
        FROM students s
        JOIN enrollments e ON s.student_id = e.student_id
        WHERE s.student_id = ?
        """,
        (42000,),
    ),
    (
        "Q4: Leading Wildcard Trap",
        "SELECT * FROM students WHERE name LIKE ?",
        ("%9999",),
    ),
]


def run_baseline():
    size_mb = os.path.getsize(DB_NAME) / (1024 * 1024)
    print(f"Database: {DB_NAME} | Baseline Size (no secondary indexes): {size_mb:.2f} MB\n")

    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()

    for label, sql, params in QUERIES:
        # 1. Inspect the query planner's strategy
        plan_rows = cur.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()
        plan_text = " -> ".join(row[3] for row in plan_rows)

        # 2. Warmup run (so OS file-cache effects don't skew only Q1)
        rows = cur.execute(sql, params).fetchall()

        # 3. Timed runs
        timings_ms = []
        for _ in range(RUNS):
            start = time.perf_counter()
            cur.execute(sql, params).fetchall()
            timings_ms.append((time.perf_counter() - start) * 1000)

        avg_ms = sum(timings_ms) / len(timings_ms)
        min_ms = min(timings_ms)

        print(f"{label}")
        print(f"  Plan   : {plan_text}")
        print(f"  Result : {len(rows)} row(s) returned")
        print(f"  Avg    : {avg_ms:.2f} ms (min: {min_ms:.2f} ms)\n")

    conn.close()


if __name__ == "__main__":
    run_baseline()