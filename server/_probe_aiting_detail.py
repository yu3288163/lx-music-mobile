#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探测爱听网各类条目（歌手/歌单/专辑/MV）的 detailContent 输出，判断能否展开成歌曲。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

server.load_sources()
inst = server.SPIDERS[server.AITING_KEY]["inst"]
print("AITING_KEY =", server.AITING_KEY)

CASES = [
    ("歌手-林俊杰", "https://www.22a5.com/singer/exlm.html"),
    ("歌单", "https://www.22a5.com/playlist/mgsgaedlem.html"),
    ("专辑", "https://www.22a5.com/album/exkllskcc.html"),
    ("MV", "https://www.22a5.com/mp4/eacxslaed.html"),
    ("电台", "https://www.22a5.com/radio/dllslked.html"),
]

for nm, url in CASES:
    t0 = time.time()
    try:
        with server.spider_lock():
            d = inst.detailContent([url]) or {}
        lst = d.get("list") or []
        songs = []
        if lst:
            v = lst[0]
            songs = server._split_play_url(v.get("vod_play_from"), v.get("vod_play_url"))
        print("--- %-10s %-46s 详情条目=%d 歌曲=%d 耗时=%.1fs" % (nm, url, len(lst), len(songs), time.time() - t0))
        for s in songs[:3]:
            print("      [%s] %s | id=%s..." % (s.get("flag"), s.get("name"), str(s.get("id"))[:60]))
    except Exception as e:
        print("--- %-10s %-46s 异常=%r 耗时=%.1fs" % (nm, url, e, time.time() - t0))
