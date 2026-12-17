#!/usr/bin/env python3
"""원본 CNPG Cluster와 복원 Cluster의 테이블별 행 수·md5를 비교한다.

    python3 compare-restore.py -n postgres-prod postgres-prod postgres-prod-restore
    python3 compare-restore.py -n postgres-dev postgres-dev postgres-dev-restore -d homelab

kubectl이 되는 곳에서 실행한다 (k8s-master). 각 Cluster의 primary Pod에서 psql을 실행하고,
결과를 Markdown 표로 출력한다. 전부 일치하면 종료 코드 0, 하나라도 다르면 1.
md5는 행을 텍스트로 바꿔 정렬한 뒤 이어 붙인 값이다. 테이블 전체를 읽으므로 큰 DB에는 맞지 않는다.
원본에 복원 시점 이후 쓰기가 있으면 그 테이블은 다르게 나온다.
"""
import argparse
import subprocess
import sys


def psql(namespace, cluster, db, sql):
    pod = subprocess.run(
        ["kubectl", "-n", namespace, "get", "pod", "-o", "name",
         "-l", f"cnpg.io/cluster={cluster},cnpg.io/instanceRole=primary"],
        check=True, capture_output=True, text=True).stdout.split()
    if not pod:
        sys.exit(f"{namespace}/{cluster}: primary Pod 없음")
    out = subprocess.run(
        ["kubectl", "-n", namespace, "exec", pod[0], "-c", "postgres", "--",
         "psql", "-U", "postgres", "-d", db, "-v", "ON_ERROR_STOP=1", "-AtF", "\t", "-c", sql],
        check=True, capture_output=True, text=True).stdout
    return [line.split("\t") for line in out.splitlines() if line]


def databases(namespace, cluster):
    rows = psql(namespace, cluster, "postgres",
                "SELECT datname FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres' ORDER BY 1")
    return [r[0] for r in rows]


def tables(namespace, cluster, db):
    rows = psql(namespace, cluster, db,
                "SELECT quote_ident(schemaname) || '.' || quote_ident(tablename) FROM pg_tables"
                " WHERE schemaname NOT IN ('pg_catalog', 'information_schema') ORDER BY 1")
    return [r[0] for r in rows]


def summary(namespace, cluster, db, names):
    # 테이블마다 (행 수, md5). n_live_tup 같은 통계는 복원되지 않으므로 count(*)로 센다.
    if not names:
        return {}
    sql = " UNION ALL ".join(
        f"SELECT '{t.replace(chr(39), chr(39) * 2)}', count(*), md5(coalesce(string_agg(x::text, E'\\n' ORDER BY x::text), '')) FROM {t} x"
        for t in names)
    return {t: (n, h) for t, n, h in psql(namespace, cluster, db, sql)}


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("source", help="원본 Cluster 이름")
    p.add_argument("restore", help="복원 Cluster 이름")
    p.add_argument("-n", "--namespace", required=True)
    p.add_argument("-d", "--database", action="append",
                   help="비교할 DB (여러 번 가능). 없으면 postgres·template을 뺀 전체")
    a = p.parse_args()

    dbs = a.database or databases(a.namespace, a.source)
    print(f"| DB | 테이블 | {a.source} 행 | {a.restore} 행 | md5 | 판정 |")
    print("| --- | --- | --- | --- | --- | --- |")
    bad = 0
    for db in dbs:
        src_names = tables(a.namespace, a.source, db)
        try:
            dst_names = tables(a.namespace, a.restore, db)
        except subprocess.CalledProcessError:
            print(f"| {db} | (DB 없음) | - | - | - | 불일치 |")
            bad += 1
            continue
        src = summary(a.namespace, a.source, db, src_names)
        dst = summary(a.namespace, a.restore, db, dst_names)
        for t in sorted(set(src) | set(dst)):
            s, d = src.get(t), dst.get(t)
            ok = s == d
            bad += not ok
            same_md5 = "-" if not (s and d) else "같음" if s[1] == d[1] else "다름"
            print(f"| {db} | `{t}` | {s[0] if s else '-'} | {d[0] if d else '-'} | {same_md5} | "
                  f"{'일치' if ok else '불일치'} |")
    print(f"\n불일치 {bad}개" if bad else "\n전부 일치")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
