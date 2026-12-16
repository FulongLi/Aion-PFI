"""Exploratory cue comparisons. Unit of evaluation = visit, held out in pairs."""
import argparse
from html import escape
import json
from pathlib import Path

import numpy as np

from .alignment import align, NAMES


def summarize(frames, protocol):
    visits = {}
    for cue in protocol["cues"]:
        phase = cue["phase"]
        if phase == "go":
            continue
        visit = visits.setdefault(cue["visit"], dict(visit=cue["visit"], pair=cue["pair"],
                                                     zone=cue["zone"], valid=True))
        # Remove entry transients and the detector's 2.4 s trailing history.
        lo = protocol["start_us"] + (cue["start"] + 3)*1_000_000
        hi = protocol["start_us"] + (cue["end"] - .5)*1_000_000
        data = []
        for frame in frames:
            if lo <= frame["t_us"] < hi:
                values = [frame["links"][n]["variation"] for n in NAMES]
                if None not in values:
                    data.append(values)
        visit[phase+"_frames"] = len(data)
        if len(data) < .75*(hi-lo)/100_000:
            visit["valid"] = False
        visit[phase] = np.median(data, axis=0).tolist() if data else None
    return list(visits.values())


def fingerprint(visit):
    # One log change per link. Remove overall intensity shared by the links.
    change = np.log((np.array(visit["move"])+.005)/(np.array(visit["still"])+.005))
    return change - change.mean()


def evaluate(visits):
    for v in visits:
        v.pop("prediction", None)
    pairs = {v["pair"] for v in visits}
    full = {p for p in pairs if sorted(v["zone"] for v in visits
                                       if v["pair"] == p and v["valid"]) == ["A","B"]}
    if len(full) < 3:
        return dict(eligible_pairs=len(full), correct=None, total=0)
    valid = [v for v in visits if v["pair"] in full]
    for v in valid:
        train = [w for w in valid if w["pair"] != v["pair"]]
        distances = {}
        for z in "AB":
            center = np.mean([fingerprint(w) for w in train if w["zone"] == z], axis=0)
            distances[z] = float(np.linalg.norm(fingerprint(v)-center))
        v["prediction"] = None if np.isclose(*distances.values()) else min(distances, key=distances.get)
    return dict(eligible_pairs=len(full), correct=sum(v["prediction"] == v["zone"] for v in valid),
                total=len(valid))


def sensitivity(visits, affected):
    """Secondary analysis only. Exclude whole pairs and refit every fold."""
    if not isinstance(affected, list) or not affected or any(
            type(i) is not int or i not in {v["visit"] for v in visits} for i in affected):
        raise ValueError("Expected a non-empty list of affected visit numbers")
    excluded = {v["pair"] for v in visits if v["visit"] in affected}
    subset = [v.copy() for v in visits if v["pair"] not in excluded]
    return dict(affected=sorted(set(affected)), excluded_pairs=sorted(excluded),
                **evaluate(subset))


def save_html(folder, result):
    """Write an offline review of aggregate link changes, with no remote assets."""
    s = result["alignment"]
    held = result["held_out"]
    score = f'{held["correct"]} / {held["total"]}' if held["total"] else "不足三组"
    page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Aion · 四链路实验回顾</title><style>
    body{background:#0a1320;color:#e6edf8;font:16px/1.65 system-ui;margin:4vw auto;
    max-width:960px;padding:0 4vw}h1{font-size:clamp(26px,4vw,40px);line-height:1.2}
    section{overflow:auto}p,small,th{color:#b3c5d9}b{color:#6fe2c9}em{color:#f5be79;font-style:normal}
    table{width:100%;border-collapse:collapse;text-align:center;font-variant-numeric:tabular-nums}
    td,th{padding:.75em .45em;border-bottom:1px solid #2b3a4c;white-space:nowrap}
    td span{display:block;height:6px;margin:auto;border-radius:2px}
    footer{padding-top:2em;color:#a5b5cb;font-size:.88em}</style>
    <b>AION　 /　 PFI　 0.3.3</b><h1>两区实验　四路信道变化</h1>"""
    note = escape(result["operator_note"])
    extra = ""
    if "sensitivity" in result:
        check = result["sensitivity"]
        excluded = "、".join(map(str, check["excluded_pairs"]))
        alternate = f'{check["correct"]} / {check["total"]}' if check["total"] else "不足三组"
        extra = (f'<p>事后复算　去掉第 {excluded} 组的两区数据后，与提示一致 <b>{alternate}</b>。'
                 '下表保留全量结果。两次分析来自同一轮实验。</p>')
    page += (f'<p><em>执行记录　{note}</em></p>'
             f'<p>四路配齐 <b>{s["complete"]} / {s["ticks"]}</b>　'
             f'通过时间筛选 <b>{s["usable"]}</b>　留组预测与提示一致 <b>{score}</b></p>'
             f'{extra}'
             '<p>各格显示踏步提示期间的信道变化量中位数，减去同段静止提示期间的中位数。'
             '<b>青色表示增加</b>，<em>橙色表示降低</em>。条长按本次最大绝对差缩放。</p>'
             '<section><table><tr><th>段</th><th>提示区</th><th>N1</th><th>N2</th>'
             '<th>N3</th><th>N4</th><th>留组预测</th><th>静 / 动帧数</th></tr>')
    visits = result["visits"]
    scale = max([.001] + [abs(a-b) for v in visits if v["valid"]
                          for a,b in zip(v["move"], v["still"])])
    for v in visits:
        page += f'<tr><td>{v["visit"]}</td><td>{v["zone"]}</td>'
        if v["valid"]:
            for a,b in zip(v["move"], v["still"]):
                color = "#6fe2c9" if a >= b else "#f5be79"
                page += (f'<td>{a-b:+.4f}<span style="background:{color};'
                         f'width:{abs(a-b)/scale:.2%}"></span></td>')
        else:
            page += '<td colspan="4">覆盖不足</td>'
        page += (f'<td>{v.get("prediction") or "—"}</td>'
                 f'<td>{v["still_frames"]} / {v["move_frames"]}</td></tr>')
    page += """</table></section><footer>预测使用各链路动静变化的对数比，扣除四路共同均值。
    每次同时留出相邻一对 A 和 B。标签来自预设提示，实际执行情况需单独核对。
    本次结果仅供固定布置下的探索，不能给出人体坐标、轮廓或跨场景准确率。</footer></html>"""
    (folder / "review.html").write_text(page, encoding="utf8")


def report(folder):
    timing = folder / "timing.json"
    if timing.exists():
        protocol = None
        start = 0
        end = json.loads(timing.read_text())["seconds"] * 1_000_000
    else:
        protocol = json.loads((folder / "protocol.json").read_text())
        duration = json.loads((folder / "finished.json").read_text())["duration"]
        if duration != protocol["cues"][-1]["end"]:
            raise ValueError("Incomplete experiment")
        start = protocol["start_us"]
        end = start + duration*1_000_000
    with (folder / "aligned.jsonl").open("w", encoding="utf8") as f:
        stats, frames = align(folder, end, f, start)
    result = dict(alignment=stats)
    if protocol:
        visits = summarize(frames, protocol)
        note = folder / "operator.txt"
        result.update(labels="prompt only", visits=visits, held_out=evaluate(visits),
                      operator_note=note.read_text(encoding="utf-8-sig").strip()
                      if note.exists() else "未确认。仅与提示比较，不能据此计算实际位置识别率。")
        flags = folder / "affected.json"
        if flags.exists():
            result["sensitivity"] = sensitivity(visits, json.loads(flags.read_text(encoding="utf-8-sig")))
        save_html(folder, result)
    (folder / "summary.json").write_text(json.dumps(result, allow_nan=False, indent=2), encoding="utf8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(report(parser.parse_args().folder), indent=2))
