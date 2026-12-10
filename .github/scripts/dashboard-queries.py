#!/usr/bin/env python3
"""Grafana 대시보드 JSON에서 패널별 쿼리 목록 문서를 만든다.

    python3 .github/scripts/dashboard-queries.py          # 문서 갱신
    python3 .github/scripts/dashboard-queries.py --check  # 문서가 최신인지 검사 (CI)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "gitops/platform/monitoring/dashboards/json"
OUT = ROOT / "docs/gitops/dashboard-queries.md"
CMD = "python3 .github/scripts/dashboard-queries.py"


def cell(text):
    # 표 셀 안에서 줄바꿈과 | 를 깨지지 않게 바꾼다.
    return " ".join(str(text).split()).replace("|", "\\|")


def code(text):
    text = cell(text)
    return f"`` {text} ``" if "`" in text else f"`{text}`"


def datasource(ds):
    if isinstance(ds, dict):
        return ds.get("type") or "-"
    return ds or "-"


def variable_query(v):
    q = v.get("query")
    if isinstance(q, dict):
        q = q.get("query")
    return q or "-"


def panels(items, row="-"):
    for p in items:
        if p.get("type") == "row":
            # 펼친 row는 뒤따르는 패널이, 접힌 row는 자기 panels가 그 row에 속한다.
            row = p.get("title") or "-"
            yield from panels(p.get("panels", []), row)
            continue
        yield row, p


def render_dashboard(path):
    d = json.loads(path.read_text())
    rel = path.relative_to(SRC).as_posix()
    lines = [
        f"## {d.get('title')}",
        "",
        f"- uid: `{d.get('uid')}`",
        f"- 파일: `json/{rel}`",
        "",
    ]
    variables = d.get("templating", {}).get("list", [])
    if variables:
        lines += ["| 변수 | 유형 | 값 / 쿼리 |", "| --- | --- | --- |"]
        for v in variables:
            lines.append(f"| `{v.get('name')}` | {v.get('type')} | {code(variable_query(v))} |")
        lines.append("")

    lines += ["| 행 | 패널 | 유형 | 데이터소스 | 쿼리 |", "| --- | --- | --- | --- | --- |"]
    for row, p in panels(d.get("panels", [])):
        targets = [
            t.get("expr") or t.get("rawSql") or t.get("query")
            for t in p.get("targets", [])
            if not t.get("hide")
        ]
        targets = [t for t in targets if t]
        if not targets:
            continue
        queries = "<br>".join(code(t) for t in targets)
        lines.append(
            f"| {cell(row)} | {cell(p.get('title') or '-')} | {p.get('type')} "
            f"| {datasource(p.get('datasource'))} | {queries} |"
        )
    lines.append("")
    return lines


def render():
    lines = [
        "# 대시보드 쿼리 목록",
        "",
        "<!-- 자동 생성 문서. 직접 고치지 말고 대시보드 JSON을 고친 뒤 아래 명령으로 다시 만든다. -->",
        "",
        "`gitops/platform/monitoring/dashboards/json/`의 패널 쿼리를 그대로 옮긴 목록이다. 대시보드 JSON을",
        f"바꾸면 `{CMD}`로 다시 만든다. CI(GitOps Validate)가 이 문서가 최신인지 검사한다.",
        "대상 리소스, 수집 구성, 요약 설명은 [대시보드 지표와 수집 구성](dashboard-metrics.md)을 본다.",
        "",
    ]
    for path in sorted(SRC.glob("*/*.json")):
        lines += render_dashboard(path)
    return "\n".join(lines).rstrip() + "\n"


def main():
    content = render()
    if "--check" in sys.argv[1:]:
        current = OUT.read_text() if OUT.exists() else ""
        if current != content:
            print(f"❌ {OUT.relative_to(ROOT)}가 대시보드 JSON과 다르다. `{CMD}`로 다시 만든다.")
            return 1
        print(f"✅ {OUT.relative_to(ROOT)} 최신")
        return 0
    OUT.write_text(content)
    print(f"갱신: {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
