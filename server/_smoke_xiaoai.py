#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对本地网关做 HTTP 冒烟：真榜单取歌、目录类卡片、卡片二次展开、取链。"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request

# 沙箱代理会让本机回环请求走死代理，必须清掉
for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "all_proxy"):
    os.environ.pop(k, None)
os.environ["no_proxy"] = "*"

BASE = os.environ.get("LX_BASE", "http://127.0.0.1:8899")


def get(path):
    t0 = time.time()
    with urllib.request.urlopen(BASE + path, timeout=90) as r:
        body = json.loads(r.read().decode("utf-8"))
    return body, time.time() - t0


def show(title, path, peek=None):
    try:
        body, dt = get(path)
    except Exception as e:
        print("[FAIL] %-22s %r (%.1fs)" % (title, e, time.time() - 0))
        return None
    if isinstance(body, dict) and "error" in body:
        print("[ERR ] %-22s %s (%.1fs)" % (title, body["error"], dt))
        return None
    lst = body.get("list", []) if isinstance(body, dict) else []
    head = ""
    if lst and peek:
        head = " | 首条: %s" % str(lst[0].get(peek))[:34]
    print("[OK  ] %-22s 条数=%-4d %s (%.1fs)" % (title, len(lst), head, dt))
    return body


q = urllib.parse.quote

print("=== 1. 排行榜：真榜单（34 个抽样 6）===")
for tid, nm in [("/list/douyin.html", "抖音热歌榜"), ("/list/yytop.html", "粤语金曲榜"),
                ("/list/ktvtop.html", "KTV点唱榜"), ("/list/sctop.html", "说唱先锋榜"),
                ("/list/djwuqu.html", "DJ舞曲大全"), ("/list/jptop.html", "日本排行榜")]:
    show(nm, "/songs?url=" + q("s3~~" + tid), "name")

print("\n=== 2. 目录类分类（卡片，应秒回）===")
for tid, nm in [("/playtype/index.html", "歌单"), ("/albumlist/index.html", "新碟"),
                ("/singerlist/huayu/male/index/index.html", "华语男歌手"),
                ("/mvlist/oumei.html", "高清MV"), ("/radiolist/index.html", "电台")]:
    show(nm, "/songs?url=" + q("s3~~" + tid), "name")

print("\n=== 3. 卡片二次展开 /xiaoai/detail ===")
for url, nm in [("https://www.22a5.com/playlist/mgsgaedlem.html", "歌单→歌曲"),
                ("https://www.22a5.com/singer/exlm.html", "林俊杰→歌曲"),
                ("https://www.22a5.com/album/exkllskcc.html", "专辑→歌曲"),
                ("https://www.22a5.com/radio/dllslked.html", "电台→节目")]:
    b = show(nm, "/xiaoai/detail?url=" + q(url), "name")
    if b and b.get("list"):
        print("        样例: %s —— %s" % (b["list"][0].get("name"), b["list"][0].get("singer")))

print("\n=== 4. 取链 /xiaoai/play ===")
b, _ = get("/songs?url=" + q("s3~~/list/top.html"))
sid = b["list"][0]["id"]
r, dt = get("/xiaoai/play?id=" + q(sid))
print("[%s] 取链 %s (%.1fs) header=%s" % ("OK  " if r.get("url") else "ERR ",
                                          str(r.get("url"))[:78], dt, list((r.get("header") or {}).keys())))
