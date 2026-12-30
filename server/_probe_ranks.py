#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量验证 22a5 真·音乐榜（/list/*.html）能否出歌。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

RANKS = [
    ("/list/top.html", "TOP榜单"), ("/list/new.html", "新歌榜"), ("/list/hot.html", "网络红歌榜"),
    ("/list/douyin.html", "抖音热歌榜"), ("/list/kuaishou.html", "快手热歌榜"),
    ("/list/kuwo.html", "酷我飙升榜"), ("/list/kwyc.html", "酷我原创榜"),
    ("/list/ustop.html", "欧美金曲榜"), ("/list/jptop.html", "日本排行榜"),
    ("/list/krtop.html", "韩国排行榜"), ("/list/ygtop.html", "英国排行榜"),
    ("/list/yytop.html", "粤语金曲榜"), ("/list/ystop.html", "影视金曲榜"),
    ("/list/ktvtop.html", "KTV点唱榜"), ("/list/sctop.html", "说唱先锋榜"),
    ("/list/gfhot.html", "古风音乐榜"), ("/list/dytop.html", "电音热歌榜"),
    ("/list/hktop.html", "爱听电音榜"), ("/list/djwuqu.html", "DJ舞曲大全"),
    ("/list/vip.html", "会员喜爱榜"), ("/list/blhot.html", "80后热歌榜"),
    ("/list/wlhot.html", "网红新歌榜"), ("/list/ndtop.html", "音乐先锋榜"),
    ("/list/newzy.html", "综艺新歌榜"), ("/list/newacg.html", "ACG新歌榜"),
    ("/list/share.html", "音乐热评榜"), ("/list/cztop.html", "车载歌曲榜"),
    ("/list/jstop.html", "跑步健身榜"), ("/list/sqtop.html", "睡前放松榜"),
    ("/list/tqltop.html", "通勤路上榜"), ("/list/vlogtop.html", "Vlog必备榜"),
    ("/list/aytop.html", "熬夜修仙榜"), ("/list/bbtop.html", "宝宝哄睡榜"),
    ("/list/xrtop.html", "夏日畅爽榜"),
]

server.load_sources()
inst = server.SPIDERS[server.AITING_KEY]["inst"]
ok = []
for tid, nm in RANKS:
    t0 = time.time()
    try:
        with server.spider_lock():
            r = inst.categoryContent(tid, 1, False, {}) or {}
        lst = r.get("list", [])
        n_song = sum(1 for v in lst if "/mp3/" in str(v.get("vod_id") or ""))
        flag = "OK " if n_song else "空 "
        if n_song:
            ok.append((tid, nm))
        print("%s %-12s %-24s 条目=%-4d 歌曲=%-4d %.1fs" % (flag, nm, tid, len(lst), n_song, time.time() - t0))
    except Exception as e:
        print("ERR %-12s %-24s %r %.1fs" % (nm, tid, e, time.time() - t0))

print("\n可用榜单 %d/%d" % (len(ok), len(RANKS)))
print("RANKS = [")
for tid, nm in ok:
    print('    ("%s", "%s"),' % (tid, nm))
print("]")
