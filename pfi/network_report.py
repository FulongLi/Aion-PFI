"""Summarise a network run using host UTC reception times and no LAN metadata."""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
from statistics import median


def report(folder):
    links = {}
    shared = None
    for path in sorted(folder.glob("node-0[1-4].jsonl")):
        seconds = set()
        rtt = []
        first = last = None
        with path.open(encoding="utf8") as stream:
            for line in stream:
                if not line.endswith("\n"):
                    break
                row = json.loads(line)
                if row["node"] != path.stem:
                    raise ValueError("Node and recording filename disagree")
                if row["type"] != "measurement":
                    continue
                first = first or row
                last = row
                seconds.add(int(datetime.fromisoformat(row["utc"]).timestamp()))
                rtt.append(row["rtt_ms"])
        shared = seconds if shared is None else shared & seconds
        if not first:
            links[path.stem] = dict(accepted=0)
            continue
        duration = (datetime.fromisoformat(last["utc"])-datetime.fromisoformat(first["utc"])).total_seconds()
        links[path.stem] = dict(accepted=len(rtt), polls_through_last_reply=last["polls"],
                                hz=round((len(rtt)-1)/duration, 2) if duration > 0 else None,
                                median_ms=round(median(rtt), 2), p95_ms=sorted(rtt)[int(.95*len(rtt))],
                                missing=last["missing"], rejected=last["rejected"], reboots=last["reboots"])
    run = longest = 0
    previous = None
    for second in sorted(shared or ()):
        run = run+1 if previous is not None and second==previous+1 else 1
        longest = max(longest, run)
        previous = second
    return dict(links=links, longest_shared_utc_seconds=longest,
                four_node_coverage=len(links)==4 and longest>0)


def save_html(folder, stats):
    """Render private, per-second receipt counts. Never embed raw frames."""
    counts = {}
    for name in stats["links"]:
        counts[name] = Counter()
        with (folder / (name + ".jsonl")).open(encoding="utf8") as stream:
            for line in stream:
                if line.endswith("\n"):
                    row = json.loads(line)
                    if row["type"] == "measurement":
                        counts[name][int(datetime.fromisoformat(row["utc"]).timestamp())] += 1
    ticks = set().union(*counts.values())
    if not ticks:
        raise ValueError("No measurements to plot")
    start, end = min(ticks), max(ticks)
    size = end-start+1
    peak = max(max(c.values(), default=0) for c in counts.values())
    page = ['''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Aion PFI · 无线组网实测</title>
<style>
body{max-width:1000px;margin:auto;padding:4vw 5%;font:16px/1.6 "Segoe UI",sans-serif;background:#0a121b;color:#edf5fa}
header,b{color:#78efd2}h1{font-weight:500}header{letter-spacing:3px}
section{background:#111e2a;padding:16px 22px;margin:12px 0;border-radius:12px;border:1px solid #263847}
small,p{color:#acc0cf}svg{display:block;width:100%;height:72px;margin:10px 0}
.line{display:flex;flex-wrap:wrap;justify-content:space-between;gap:10px}
</style><header>AION &nbsp; / &nbsp; PFI 0.3.2</header><h1>无线节点接收记录</h1>''']
    page.append(f'<p>记录节点 {len(counts)} 个 · 各记录节点连续共同有数据的最长区间 '
                f'{stats["longest_shared_utc_seconds"]} 个自然秒</p>')
    page.append(f'<small>各图使用相同刻度，每列为一个 UTC 自然秒内收到的有效帧数。'
                f'纵轴 0 到 {peak} 帧，首尾两列可能不足一秒。</small>')
    for name, c in counts.items():
        r = stats["links"][name]
        page.append(f'<section><div class="line"><b>{name.upper()}</b>'
                    f'<span>{r["accepted"]:,} 帧 · {r.get("hz") or "—"} Hz</span></div>')
        bars = ' '.join(f'M{t-start+.5} {peak}v-{v}' for t,v in sorted(c.items()))
        page.append(f'<svg role="img" aria-label="每秒有效帧数" viewBox="0 0 {size} {peak}" '
                    f'preserveAspectRatio="none"><path d="{bars}" stroke="#76daca" stroke-width=".84"/></svg>')
        if c:
            page.append(f'<div class="line"><small>往返中位数 {r["median_ms"]} ms · P95 {r["p95_ms"]} ms</small>'
                        f'<small>缺号 {r["missing"]} · 拒收 {r["rejected"]} · 重启 {r["reboots"]}</small></div>')
        page.append('</section>')
    page.append('<p>这里只统计无线回传质量，不能据此判断人体位置或节点时钟是否同步。</p></html>')
    with (folder / "network-report.html").open("x", encoding="utf8") as output:
        output.write("\n".join(page))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--html", action="store_true", help="Save network-report.html beside the captures")
    args = parser.parse_args()
    stats = report(args.folder)
    if args.html:
        save_html(args.folder, stats)
    print(json.dumps(stats, indent=2))
