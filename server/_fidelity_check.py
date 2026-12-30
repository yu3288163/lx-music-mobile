# -*- coding: utf-8 -*-
"""忠实直通验证：网关 HTTP 输出 == 原版 py 直跑输出（模拟 TVBox 应用直接跑 py）"""
import importlib.util
import json
import os
import urllib.request
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "http://127.0.0.1:8899"
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api(path):
    with op.open(BASE + path, timeout=40) as r:
        return json.load(r)


def load_py(fn, modname):
    spec = importlib.util.spec_from_file_location(modname, fn)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Spider()


def songs_of(vod_play_url):
    out = []
    for ep in str(vod_play_url or "").split("#"):
        ep = ep.strip()
        if not ep:
            continue
        name, _, sid = ep.partition("$")
        out.append((name, sid))
    return out


def cmp_category(src, tid, pg, pyfile, label):
    gw = api("/category?src=%s&tid=%s&pg=%s" % (src, tid, pg))
    sp = load_py(pyfile, "direct_" + src)
    d = sp.categoryContent(tid, pg, False, {})
    gwl, dl = gw.get("list") or [], d.get("list") or []
    print("[%s] 分类 %s pg=%s" % (label, tid, pg))
    print("  数量: 网关=%d 直跑=%d  %s" % (len(gwl), len(dl), "OK" if len(gwl) == len(dl) else "*** DIFF"))
    gnames = [v.get("vod_name") for v in gwl]
    dnames = [v.get("vod_name") for v in dl]
    print("  前5名: 网关=%s" % gnames[:5])
    print("         直跑=%s  %s" % (dnames[:5], "OK" if gnames == dnames else "*** DIFF"))
    for k in ("page", "pagecount", "limit", "total"):
        print("  %-9s 网关=%s 直跑=%s %s" % (k, gw.get(k), d.get(k),
              "OK" if gw.get(k) == d.get(k) else "(网关封套)"))
    return gwl, dl


def cmp_detail(src, vid, pyfile, label):
    gw = api("/detail?src=%s&ids=%s" % (src, urllib.parse.quote(vid)))
    sp = load_py(pyfile, "direct_" + src)
    d = sp.detailContent([vid])
    gv = (gw.get("list") or [{}])[0]
    dv = (d.get("list") or [{}])[0]
    # 网关 /detail 返的是已拆好的 songs 数组；直跑 py 返的是 vod_play_url 原文
    gs = [(s.get("name"), s.get("id")) for s in (gv.get("songs") or [])]
    ds = songs_of(dv.get("vod_play_url"))
    print("[%s] 详情 %s" % (label, vid[:24]))
    print("  歌曲数: 网关=%d 直跑=%d  %s" % (len(gs), len(ds), "OK" if len(gs) == len(ds) else "*** DIFF"))
    print("  remarks: 网关=%r 直跑=%r  %s" % (gv.get("vod_remarks"), dv.get("vod_remarks"),
          "OK" if gv.get("vod_remarks") == dv.get("vod_remarks") else "*** DIFF"))
    same_order = [n for n, _ in gs] == [n for n, _ in ds]
    print("  歌名顺序完全一致: %s" % ("OK" if same_order else "*** DIFF"))
    print("  网关 前3=%s" % [n for n, _ in gs[:3]])
    print("  直跑 前3=%s" % [n for n, _ in ds[:3]])
    print("  网关 后3=%s" % [n for n, _ in gs[-3:]])
    print("  直跑 后3=%s" % [n for n, _ in ds[-3:]])
    return gs, ds


print("=" * 70)
print("酷我（s6 = yy/[音]酷我.py 原版直跑）")
print("=" * 70)
gwl, dl = cmp_category("s6", "1", "1", os.path.join(ROOT, "server", "sources", "[音]酷我.py"), "酷我")
if gwl:
    aid = gwl[0]["vod_id"]
    gs, ds = cmp_detail("s6", aid, os.path.join(ROOT, "server", "sources", "[音]酷我.py"), "酷我")
    # 取链对比
    if gs:
        rid = gs[0][1]
        p = api("/play?src=s6&flag=%s&id=%s" % (urllib.parse.quote("酷我音乐"), urllib.parse.quote(rid)))
        sp = load_py(os.path.join(ROOT, "server", "sources", "[音]酷我.py"), "direct_play")
        dp = sp.playerContent("酷我音乐", rid, 0)
        print("[酷我] 取链 %s" % rid)
        pu, du = p.get("url"), dp.get("url")
        print("  网关 url 类型=%s 直跑 url 类型=%s" % (type(pu).__name__, type(du).__name__))
        if isinstance(du, list):
            print("  直跑画档=%s" % du[0::2])
            print("  网关画档=%s" % (pu[0::2] if isinstance(pu, list) else "n/a"))
        print("  网关 header=%s" % json.dumps(p.get("header"), ensure_ascii=False)[:80])
        print("  直跑 header=%s" % json.dumps(dp.get("header"), ensure_ascii=False)[:80])
        print("  网关有歌词=%s 直跑有 subs=%s" % (bool(p.get("lyric")), bool(dp.get("subs"))))

print()
print("=" * 70)
print("千千音乐（s2 = yy/[音]千千音乐.py 原版直跑）")
print("=" * 70)
cmp_category("s2", "1", "1", os.path.join(ROOT, "server", "sources", "[音]千千音乐.py"), "千千")
