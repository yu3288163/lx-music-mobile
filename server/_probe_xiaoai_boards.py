#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐项探测「小爱线路」14 个爱听网榜单的返回情况（本机直跑，非 HTTP）。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import server  # noqa: E402

server.load_sources()
print("AITING_KEY =", server.AITING_KEY)
print("源数量 =", len(server.ORDER))

for tid, nm in server._XIAOAI_BOARDS:
    t0 = time.time()
    try:
        inst = server.SPIDERS[server.AITING_KEY]["inst"]
        with server.spider_lock():
            r = inst.categoryContent(tid, 1, False, {}) or {}
        lst = r.get("list", [])
        print("--- %-14s %-28s 条数=%-4d 耗时=%.1fs" % (nm, tid, len(lst), time.time() - t0))
        for v in lst[:3]:
            print("      vod_id=%s | name=%s" % (v.get("vod_id"), v.get("vod_name")))
    except Exception as e:
        print("--- %-14s %-28s 异常=%r 耗时=%.1fs" % (nm, tid, e, time.time() - t0))
