"""Offline FTM session plot. All vertical scales share a zero origin."""
import argparse
from html import escape
import json
from pathlib import Path

from .ftm import summary


def review(folders, output):
    runs = []
    for folder in folders:
        rows = list(map(json.loads, (folder / "sessions.jsonl").read_text().splitlines()))
        saved = json.loads((folder / "summary.json").read_text())
        stats = summary(rows, saved["reference_cm"])
        if stats != saved:
            raise ValueError("Capture summary mismatch")
        note = folder / "placement.txt"
        label = note.read_text(encoding="utf-8-sig").strip() if note.exists() else "距离未标定"
        runs.append((label, rows, stats))
    peak = max([1]+[r["cm"] for _, rows, _ in runs for r in rows if r["status"]=="OK"])
    top = (peak//200+1)*200
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>双节点测距 · Aion</title><style>
    body{background:#0b1420;color:#eef5ff;font:16px/1.65 system-ui;max-width:920px;padding:2em 4vw;margin:auto}
    b{color:#77edd8}p{color:#b6cadc}section{margin-top:28px;border-top:1px solid #32445a}
    h2{font-size:1.25em}svg{width:100%;height:auto}text{font:14px sans-serif;fill:#abc3d7}
    </style><b>AION　/　PFI　 0.3.5</b><h1>双节点 Wi-Fi 测距</h1>
    <p>按采集顺序展示每次成功会话的设备读数，单位为米。虚线表示中位数。
    所有图共用纵轴。摆位描述中的约数来自现场估计，无法据此确定精度。</p>"""
    for label, rows, s in runs:
        html += (f'<section><h2>{escape(label)}</h2><p>'
                 f'成功 {s["sessions"]} / {s["attempts"]} 次')
        if s["sessions"]:
            html += (f'　中位数 <b>{s["median_cm"]/100:.2f} m</b>'
                     f'　P10–P90　{s["p10_cm"]/100:.2f} – {s["p90_cm"]/100:.2f} m'
                     f'　绝对中位差 {s["mad_cm"]/100:.2f} m</p>'
                     '<svg viewBox="0 0 800 190" role="img" aria-label="测距序列">')
            for i in range(5):
                y = 170-38*i
                html += (f'<text x="4" y="{y+5}">{top*i/400:g}</text>'
                         f'<path d="M48 {y}H788" stroke="#304158"/>')
            y = 170-152*s["median_cm"]/top
            html += f'<path d="M48 {y}H788" stroke="#ffd495" stroke-dasharray="6 4"/>'
            values = [r["cm"] for r in rows if r["status"] == "OK"]
            for i, value in enumerate(values):
                x = 55+720*i/max(1,len(values)-1)
                y = 170-152*value/top
                html += (f'<circle cx="{x}" cy="{y}" r="4" fill="#77edd8">'
                         f'<title>{i+1} · {value/100:.2f} m</title></circle>')
            html += '</svg>'
        else:
            html += '</p>'
        html += '</section>'
    output.write_text(html+"</html>", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    review(args.folders, args.output)
