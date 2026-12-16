"""Display only previously scored V0.3.4 results. Never refit a classifier."""
import argparse
from html import escape
from itertools import combinations
from pathlib import Path

from .blind import CUES, read, score


def comparison(visits):
    """Descriptive reference: keep predictions fixed over every allowed assignment."""
    guesses = [v["prediction"] for v in visits]
    observed = sum(v["match"] for v in visits)
    pilot = [c["zone"] for c in CUES[::3]]
    at_least = total = 0
    for subset in combinations(range(8), 4):
        assigned = ["A" if i in subset else "B" for i in range(8)]
        if assigned == pilot:
            continue
        total += 1
        at_least += sum(a == b for a,b in zip(guesses, assigned)) >= observed
    return at_least, total


def render(folder):
    result = read(folder / "score.json")
    if result != score(folder, result["predictions_sha256"]):
        raise ValueError("Scored result does not match recorded predictions")
    note = folder / "operator.txt"
    status = note.read_text(encoding="utf-8-sig").strip() if note.exists() else "执行情况未确认"
    stats = result["alignment"]
    visits = result["visits"]
    at_least, total = comparison(visits)
    peak = max([.001]+[abs(a-b) for v in visits if v["valid"]
                        for a,b in zip(v["move"], v["still"])])
    page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Aion · 独立盲测回顾</title>
    <style>
    *{box-sizing:border-box}body{background:#0b1420;color:#eef6ff;font:16px/1.7 system-ui;
    margin:4vw auto;padding:0 4vw;max-width:1060px;font-variant-numeric:tabular-nums}
    h1{font-size:clamp(26px,4vw,44px);margin:12px 0 0}b{color:#73ead5}
    p,th,footer{color:#b4c5d6}section{display:flex;gap:1.5em;flex-wrap:wrap}
    article{flex:1;border-top:2px solid #385266;padding-top:.75em;min-width:125px}
    strong{display:block;font-size:clamp(22px,3vw,34px)}
    div{overflow:auto}table{width:100%;text-align:center;border-collapse:collapse}
    th,td{white-space:nowrap;padding:.65em .45em;border-bottom:1px solid #23394a}
    i{display:block;height:5px;margin:auto;border-radius:2px}em{color:#ffbd79;font-style:normal}
    footer{font-size:14px;overflow-wrap:anywhere}code{color:#c8dcee}
    </style><b>AION　/　PFI　 0.3.4</b><h1>独立 A / B 盲测</h1>"""
    page += (f'<p>{escape(status)}</p><section>'
             f'<article>预测与提示一致<strong>{result["matches"]} / 8</strong></article>'
             f'<article>未判定<strong>{result["abstentions"]}</strong></article>'
             f'<article>对齐通过<strong>{stats["usable"]} / {stats["ticks"]}</strong></article>'
             '</section><h2>逐段回顾</h2><p>各链路显示踏步提示期间的变化量中位数减去静止提示期间的中位数。'
             '<b>青色增加</b>，<em>橙色降低</em>。条长按最大绝对差缩放。</p>'
             '<div><table><tr><th>段</th><th>提示</th><th>预测</th><th>一致</th>'
             '<th>N1</th><th>N2</th><th>N3</th><th>N4</th><th>静 / 动帧</th></tr>')
    for v in visits:
        mark = "<b>是</b>" if v["match"] else "<em>否</em>"
        page += (f'<tr><td>{v["visit"]}</td><td>{v["cue"]}</td>'
                 f'<td>{v["prediction"] or "—"}</td><td>{mark}</td>')
        if v["valid"]:
            for a,b in zip(v["move"], v["still"]):
                color = "#73ead5" if a >= b else "#ffbd79"
                page += (f'<td>{a-b:+.4f}<i style="width:{abs(a-b)/peak:.1%};'
                         f'background:{color}"></i></td>')
        else:
            page += '<td colspan="4">覆盖不足</td>'
        page += f'<td>{v["still_frames"]} / {v["move_frames"]}</td></tr>'
    page += (f'</table></div><h2>如何理解结果</h2><p>模型只使用上轮全部 8 段训练。'
             '本轮按新顺序采集，预测保存后才与提示比对。所有段均计入，缺测或平局计为未命中。</p>'
             f'<p>固定这组预测，遍历允许的 {total} 种提示顺序，有 {at_least} 种能达到或超过本轮一致数。'
             '这是顺序对照。单次实验无法估算换房间、换人或移动节点后的表现，也没有测量人体坐标。</p>'
             '<footer>SHA-256 校验记录<br>')
    for name,key in (("模型",result["lock"]["model"]),("提示",result["lock"]["key"]),
                     ("预测",result["predictions_sha256"])):
        page += f'{name}　<code>{escape(key)}</code><br>'
    (folder / "review.html").write_text(page+"</footer></html>", encoding="utf8")
    return at_least, total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print("Assignments at least as good / allowed", render(parser.parse_args().folder))
