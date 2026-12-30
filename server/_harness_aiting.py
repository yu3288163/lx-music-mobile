# -*- coding: utf-8 -*-
"""临时探针：跑 [音]爱听音乐.py，dump 真实站点结构（分类 / 搜索 / 歌曲详情 / MV 详情）。"""
import os, sys, json, importlib.util

# 直连（沙箱代理会吞外部请求）
for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "no_proxy", "NO_PROXY"):
    os.environ.pop(k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "base"))

FN = "[音]爱听音乐.py"
path = os.path.join(HERE, "sources", FN)
spec = importlib.util.spec_from_file_location("probe_aiting", path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
inst = mod.Spider()

def s(txt):
    return txt

# 1) homeContent
print("===== HOME CLASSES =====")
hc = inst.homeContent(True)
for c in hc.get("class", []):
    print(" ", c["type_name"], "->", c["type_id"])
print("filters keys:", list(hc.get("filters", {}).keys()))

# 2) search
print("\n===== SEARCH '起风了' =====")
sr = inst.searchContent("起风了", False, 1)
for it in sr.get("list", [])[:8]:
    print("  ", it.get("vod_name"), "|", it.get("vod_id"))

# 3) 找一个歌曲详情 dump
def dump_detail(vod_id, tag):
    print("\n===== DETAIL (%s) %s =====" % (tag, vod_id))
    doc = inst.getpq(vod_id)
    # 保存 HTML 供检查
    html = doc.outer_html() if hasattr(doc, "outer_html") else ""
    try:
        html = doc.html()
    except Exception:
        html = ""
    fn = os.path.join(HERE, "_probe_%s.html" % tag)
    with open(fn, "w", encoding="utf-8") as f:
        f.write(html)
    print("  saved html ->", fn, "len", len(html))
    d = inst.detailContent([vod_id])
    for v in d.get("list", []):
        print("  vod_name:", v.get("vod_name"))
        print("  vod_play_from:", repr(v.get("vod_play_from")))
        print("  vod_play_url:")
        for line in (v.get("vod_play_url") or "").split("#"):
            print("     ", line[:200])

# 取搜索里第一个像歌曲的条目
for it in sr.get("list", []):
    vid = it.get("vod_id", "")
    if any(x in vid for x in ("/mp3/", "/song/", "/radio/", "/radioplay/")):
        dump_detail(vid, "song")
        break
else:
    print("\n[!] 搜索结果里没有歌曲条目，尝试榜单")
    top = inst.categoryContent("/list/top.html", 1, False, {})
    for it in top.get("list", [])[:3]:
        vid = it.get("vod_id", "")
        if any(x in vid for x in ("/mp3/", "/song/", "/radio/", "/radioplay/")):
            dump_detail(vid, "song")
            break

# 4) MV 分类找一条 dump
print("\n===== MV category =====")
mv = inst.categoryContent("/mvlist/oumei.html", 1, False, {})
for it in mv.get("list", [])[:5]:
    print("  ", it.get("vod_name"), "|", it.get("vod_id"))
if mv.get("list"):
    dump_detail(mv["list"][0]["vod_id"], "mv")
