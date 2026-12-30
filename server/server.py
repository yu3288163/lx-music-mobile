#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LX「TVBox音乐」网关 —— 把 DrPY 格式的 py 音乐源以 HTTP API 暴露给 LX 音乐 App。

设计目标：
  * py 源零修改：sources/ 目录丢 .py 文件即可，更新源 = 换文件 + 重启（或 /reload）
  * App 只配一个地址：/sources 返回全部源，/search 跨源聚合，一个 URL 通吃
  * 纯标准库：不依赖 FastAPI/Flask，NAS 上有 python3 就能跑；Docker 只需装 py 源自己的依赖

接口（与 TVBox 的方法一一对应）：
  GET  /health                    探活
  GET  /sources                   源列表 [{key,name}]
  GET  /tags                      所有源的分类（按源分组，供 App 歌单页标签）
  GET  /category?src&tid&pg       某源某分类的内容（卡片）
  GET  /detail?src&ids            详情：vod_play_url 拆成歌曲列表
  GET  /search?key&pg&limit       跨所有源聚合搜索
  GET  /play?src&flag&id          取播放地址（附 header / 歌词）
  POST /reload                    重载 sources 目录（换了 py 不用重启进程）
"""

import base64
import contextlib
import importlib.util
import json
import os
import re
import sys
import time
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, wait
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # 让 base.spider 可被 import

SOURCES_DIR = os.environ.get("LX_SOURCES_DIR", os.path.join(HERE, "sources"))
# 适配器源（酷狗音乐.py/酷我音乐.py）要 import 同目录的函数模块（kugou/kuwo）。
# 放末尾：不影响标准库与 base 的解析优先级。
if os.path.isdir(SOURCES_DIR) and SOURCES_DIR not in sys.path:
    sys.path.append(SOURCES_DIR)
PORT = int(os.environ.get("LX_PORT") or os.environ.get("PORT") or "8899")
TOKEN = os.environ.get("LX_TOKEN", "").strip()          # 置空则不鉴权（内网用）
SEARCH_WORKERS = int(os.environ.get("LX_SEARCH_WORKERS", "8"))
SEARCH_TIMEOUT = float(os.environ.get("LX_SEARCH_TIMEOUT", "20"))
SPIDER_LOCK = threading.Lock()   # 串行化对同一个 py 爬虫实例的调用（共享 session，非线程安全）
# 取锁超时：上游（22a5 等）偶发挂起时会长期占住全局锁，导致后续请求全部排队饿死
# （实测 App 侧 60s 超时、服务端却 90s 无响应）。给锁加超时，宁可快速失败也别雪崩。
SPIDER_LOCK_TIMEOUT = float(os.environ.get("LX_SPIDER_LOCK_TIMEOUT", "25"))


@contextlib.contextmanager
def spider_lock():
    """带超时的全局爬虫锁：拿不到就快速失败，避免整站被一个慢请求拖死。"""
    got = SPIDER_LOCK.acquire(timeout=SPIDER_LOCK_TIMEOUT)
    if not got:
        raise RuntimeError("上游繁忙：爬虫锁等待超时，请稍后重试")
    try:
        yield
    finally:
        SPIDER_LOCK.release()
AITING_KEY = None                # 爱听音乐网（22a5）源在 SPIDERS 里的 key，供 /xiaoai/* 与 /songs 复用


def log(*a):
    print(time.strftime("[%H:%M:%S]"), *a, flush=True)


# --------------------------------------------------------------------------- #
#  源加载
# --------------------------------------------------------------------------- #
def _safe_key(name):
    k = re.sub(r"[^0-9A-Za-z_-]+", "_", (name or "src").strip()).strip("_")
    return k or "src"


SPIDERS = {}  # key -> {"name","file","inst"}
ORDER = []    # 保持加载顺序

# 部分 py 的 getName() 不可靠（两个 DJ 源都返回"DJ呦呦"、酷我返回"小心儿悠悠"、
# 枫叶返回"首页"），这里按文件名指定显示名；没列到的源用 getName()，再退化用文件名。
DISPLAY_OVERRIDES = {
    "[音]酷我音乐.py": "酷我音乐",
    "[音]酷我.py": "酷我音乐",
    "[音]枫叶音乐.py": "枫叶音乐",
    "[音]DJ哟哟.py": "DJ哟哟",
    "[音]DJ呦呦.py": "DJ呦呦",
    "[音]千千音乐.py": "千千音乐",
    "[音]影子音乐.py": "影子音乐",
    "[音]爱听音乐.py": "爱听音乐",
    "[音]音乐聚合.py": "音乐聚合",
    "汽水音乐.py": "汽水音乐",
    # 小爱服务器原版文件经适配器接入（kugou.py/kuwo.py 是函数模块，无 Spider 类，跳过属正常）
    "酷狗音乐.py": "酷狗音乐",
    "酷我音乐.py": "酷我音乐",
}


def _safe_key(name):
    k = re.sub(r"[^0-9A-Za-z_-]+", "_", (name or "src").strip()).strip("_")
    return k or "src"


def _display_name(fn, inst):
    """显示名：覆盖表 > getName() > 文件名去扩展；重名时由调用方加文件名后缀。"""
    if fn in DISPLAY_OVERRIDES:
        return DISPLAY_OVERRIDES[fn]
    try:
        n = (inst.getName() or "").strip()
    except Exception:
        n = ""
    return n or fn[:-3]


def load_sources():
    global ORDER, AITING_KEY
    SPIDERS.clear()
    ORDER = []
    AITING_KEY = None
    if not os.path.isdir(SOURCES_DIR):
        log("sources 目录不存在:", SOURCES_DIR)
        return
    used_names = {}
    for fn in sorted(os.listdir(SOURCES_DIR)):
        if not fn.endswith(".py") or fn.startswith("_"):
            continue
        path = os.path.join(SOURCES_DIR, fn)
        try:
            modname = "lxsrc_%s" % re.sub(r"[^0-9A-Za-z]", "_", fn[:-3])
            spec = importlib.util.spec_from_file_location(modname, path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            cls = getattr(mod, "Spider", None)
            if cls is None:
                log("跳过（无 Spider 类）:", fn)
                continue
            inst = cls()
            name = _display_name(fn, inst)
            # 重名（如两个 DJ 源）加文件名后缀区分
            if name in used_names:
                name = "%s·%s" % (name, fn[:-3])
            used_names[name] = True
            key = "s%d" % len(ORDER)  # 索引式 key，避免非 ASCII 被清空后相撞
            SPIDERS[key] = {"name": name, "file": fn, "inst": inst}
            ORDER.append(key)
            if AITING_KEY is None and inst.getName() == "爱听音乐":
                AITING_KEY = key
            log("已加载: %-24s -> %s (%s)" % (fn, key, name))
        except Exception as e:
            log("加载失败:", fn, repr(e))
    log("共 %d 个源" % len(ORDER))


# --------------------------------------------------------------------------- #
#  工具
# --------------------------------------------------------------------------- #
def _split_play_url(vod_play_from, vod_play_url):
    """TVBox 的 vod_play_url 拆成歌曲列表。

    格式：`名字$id#名字2$id2`；多播放器时 from/url 都用 `$$$` 分隔。
    返回 [{"name","flag","id"}]，flag 为播放器名（playerContent 第一个参数）。
    """
    froms = [x for x in str(vod_play_from or "").split("$$$") if x] or [""]
    urls = [x for x in str(vod_play_url or "").split("$$$") if x] or [""]
    songs = []
    for i, block in enumerate(urls):
        flag = froms[i] if i < len(froms) else froms[0]
        for ep in str(block).split("#"):
            ep = ep.strip()
            if not ep:
                continue
            if "$" in ep:
                nm, _, eid = ep.partition("$")
            else:
                nm, eid = ep, ep
            songs.append({"name": nm.strip() or eid.strip(), "flag": flag, "id": eid.strip()})
    return songs


def _pick_url(raw):
    """playerContent 的 url 字段可能是字符串，也可能是 [画质,url,画质,url...]。
    只认 http(s)/data/file 协议——py 源失败时会返回 parse:1 + url:原始id
    （如 'so:12345'），那不是链接，不能给播放器，否则报 unknown url type。"""
    if not raw:
        return ""
    if isinstance(raw, str):
        u = raw.strip()
        if u.lower().startswith(("http://", "https://", "data:", "file:")):
            return u
        return ""
    if isinstance(raw, list) and raw:
        if isinstance(raw[0], str) and raw[0].lower().startswith(("http://", "https://", "data:", "file:")):
            cand = [x for x in raw if isinstance(x, str) and x.strip()]
        else:
            cand = [x for x in raw[1::2] if isinstance(x, str) and x.strip()]
        cand = [x for x in cand if x.strip().lower().startswith(("http://", "https://", "data:", "file:"))]
        return cand[-1] if cand else ""
    if isinstance(raw, dict):
        for k in ("url", "Url", "URL"):
            if isinstance(raw.get(k), str) and raw[k].strip():
                return raw[k].strip()
    return ""


def _ssa_time_to_sec(t):
    """H:MM:SS.cc -> 秒"""
    try:
        h, m, rest = t.split(":")
        s, _, cs = rest.partition(".")
        return int(h) * 3600 + int(m) * 60 + int(s) + (int(cs.ljust(2, "0")[:2]) / 100.0)
    except Exception:
        return 0.0


def _fmt_lrc(sec):
    m = int(sec // 60)
    s = sec - m * 60
    return "[%02d:%05.2f]" % (m, s)


def _ssa_to_lrc(ssa_text):
    """SSA 字幕转 LRC（酷我/DJ 源把歌词放在 subs 的 data url 里）。"""
    out = {}
    for line in ssa_text.splitlines():
        line = line.strip()
        if not line.startswith("Dialogue:"):
            continue
        parts = line.split(",", 9)
        if len(parts) < 10:
            continue
        start = _ssa_time_to_sec(parts[1].strip())
        text = parts[9].strip()
        if text:
            out.setdefault(round(start, 2), text)
    return "\n".join("%s%s" % (_fmt_lrc(t), out[t]) for t in sorted(out))


def _extract_lyric(play_result, sid=""):
    """从 playerContent 结果里提取 LRC 歌词。"""
    if not isinstance(play_result, dict):
        return ""
    lyr = play_result.get("lyric") or play_result.get("lrc")
    if isinstance(lyr, str) and "[" in lyr:
        return lyr
    if isinstance(lyr, list) and lyr:
        lyr = lyr[0]
        if isinstance(lyr, str) and "[" in lyr:
            return lyr
    for sub in play_result.get("subs") or []:
        if not isinstance(sub, dict):
            continue
        u = str(sub.get("url") or "")
        if u.startswith("data:") and ";base64," in u:
            try:
                raw = base64.b64decode(u.split(";base64,", 1)[1]).decode("utf-8", "replace")
                lrc = _ssa_to_lrc(raw)
                if lrc:
                    return lrc
            except Exception:
                pass
    # 兜底：部分源（如音乐聚合）把 LRC 放在 id 的 base64 载荷里
    if sid:
        for cand in (sid, sid.split(":", 1)[-1]):
            try:
                pad = cand + "=" * (-len(cand) % 4)
                raw = base64.b64decode(pad).decode("utf-8", "replace")
                if raw.lstrip()[:1] == "{":
                    obj = json.loads(raw)
                    lrc = obj.get("lrc") or obj.get("lyric") or ""
                    if isinstance(lrc, str) and "[" in lrc:
                        return lrc
            except Exception:
                continue
    return ""


def _call_play(inst, flag, sid, fallback_detail=True):
    """取链；playerContent 没给 url 时，用 detailContent 兜底拆第一条再取。"""
    r = {}
    try:
        r = inst.playerContent(flag, sid, []) or {}
    except Exception as e:
        log("playerContent 异常:", repr(e))
        r = {}
    url = _pick_url(r.get("url"))
    # 第一次调用的歌词先留着：兜底会再调一次 playerContent（不同 id），
    # 有些源（如影子音乐）只在原始 id 上能取到歌词，别被覆盖丢了
    first_lyric = _extract_lyric(r, sid)
    first_header = r.get("header") or {}
    if not url and fallback_detail:
        try:
            d = inst.detailContent([sid]) or {}
            vod = (d.get("list") or [{}])[0]
            songs = _split_play_url(vod.get("vod_play_from"), vod.get("vod_play_url"))
            if songs:
                r = inst.playerContent(songs[0]["flag"], songs[0]["id"], []) or {}
                url = _pick_url(r.get("url"))
        except Exception as e:
            log("detailContent 兜底异常:", repr(e))
    header = r.get("header") or first_header
    lyric = _extract_lyric(r, sid) or first_lyric
    return url, header, lyric, (r.get("quality") or "")


# --------------------------------------------------------------------------- #
#  业务处理
# --------------------------------------------------------------------------- #
def api_health(_q):
    return {"ok": True, "name": "lx-tvbox-gateway", "sources": len(ORDER),
            "time": int(time.time())}


def api_test(_q):
    """兼容酷狗/酷我/小爱等设置页的「连接测试」约定（它们统一打 /test）。

    只要求 HTTP 200 + 含 ok 字段，故直接复用探活结果。"""
    return {"ok": True, "name": "lx-tvbox-gateway", "sources": len(ORDER),
            "time": int(time.time())}


def api_sources(_q):
    return {"list": [{"key": k, "name": SPIDERS[k]["name"]} for k in ORDER]}


def api_tags(_q):
    groups = []
    for k in ORDER:
        info = SPIDERS[k]
        try:
            r = info["inst"].homeContent(True) or {}
        except Exception as e:
            log("homeContent 异常:", k, repr(e))
            continue
        items = []
        for c in r.get("class") or []:
            tid = str(c.get("type_id") or "").strip()
            nm = str(c.get("type_name") or "").strip()
            if not tid or not nm:
                continue
            items.append({"parent_id": k, "parent_name": info["name"],
                          "id": "%s~%s" % (k, tid), "name": nm, "source": "tvbox"})
        if items:
            groups.append({"name": info["name"], "list": items})
    return {"tags": groups}


def api_category(q):
    src = (q.get("src") or [""])[0]
    tid = (q.get("tid") or [""])[0]
    pg = int((q.get("pg") or ["1"])[0] or 1)
    info = SPIDERS.get(src)
    if not info:
        return {"error": "源不存在: %s" % src}
    try:
        r = info["inst"].categoryContent(tid, pg, False, {}) or {}
    except Exception as e:
        log("categoryContent 异常:", src, repr(e))
        return {"error": "categoryContent 失败: %s" % e}
    lst = []
    for v in r.get("list") or []:
        lst.append({
            "vod_id": str(v.get("vod_id") or ""),
            "vod_name": str(v.get("vod_name") or ""),
            "vod_pic": str(v.get("vod_pic") or ""),
            "vod_remarks": str(v.get("vod_remarks") or ""),
        })
    return {"list": lst, "page": r.get("page") or pg,
            "pagecount": r.get("pagecount") or 1,
            "limit": r.get("limit") or 30,
            "total": r.get("total") if isinstance(r.get("total"), int) else len(lst)}


def api_detail(q):
    src = (q.get("src") or [""])[0]
    ids = (q.get("ids") or [""])[0]
    info = SPIDERS.get(src)
    if not info:
        return {"error": "源不存在: %s" % src}
    try:
        r = info["inst"].detailContent([ids]) or {}
    except Exception as e:
        log("detailContent 异常:", src, repr(e))
        return {"error": "detailContent 失败: %s" % e}
    out = []
    for vod in r.get("list") or []:
        out.append({
            "vod_id": str(vod.get("vod_id") or ids),
            "vod_name": str(vod.get("vod_name") or ""),
            "vod_pic": str(vod.get("vod_pic") or ""),
            "songs": _split_play_url(vod.get("vod_play_from"), vod.get("vod_play_url")),
        })
    return {"list": out}


def api_search(q):
    key = (q.get("key") or [""])[0].strip()
    pg = int((q.get("pg") or ["1"])[0] or 1)
    limit = int((q.get("limit") or ["30"])[0] or 30)
    if not key:
        return {"list": [], "total": 0, "allPage": 1}
    if not ORDER:
        return {"list": [], "total": 0, "allPage": 1}

    def one(k):
        info = SPIDERS[k]
        try:
            r = info["inst"].searchContent(key, False, pg) or {}
            return k, info["name"], (r.get("list") or [])
        except Exception as e:
            log("searchContent 异常:", k, repr(e))
            return k, info["name"], []

    buckets = {}  # key -> [归一化后的条目]
    with ThreadPoolExecutor(max_workers=SEARCH_WORKERS) as ex:
        futs = [ex.submit(one, k) for k in ORDER]
        wait(futs, timeout=SEARCH_TIMEOUT)
        for f in futs:
            if not f.done():
                continue
            try:
                k, sname, items = f.result()
            except Exception:
                continue
            norm = []
            for v in items:
                vod_id = str(v.get("vod_id") or "")
                if not vod_id:
                    continue
                songs = _split_play_url(v.get("vod_play_from"), v.get("vod_play_url"))
                first = songs[0] if songs else None
                norm.append({
                    "name": str(v.get("vod_name") or ""),
                    "singer": str(v.get("vod_actor") or ""),
                    "pic": str(v.get("vod_pic") or ""),
                    "src": k, "srcName": sname,
                    # 有 play_url 直接用第一条；没有则交给 /play 用 detailContent 兜底
                    "flag": (first or {}).get("flag", ""),
                    "id": (first or {}).get("id", vod_id),
                    # 无 play_url = 卡片（歌手/榜单等，py 原样，如酷我 searchContent 返歌手）。
                    # TVBox 里点它是进详情页；App 侧据此跳歌单详情而非直接播放
                    "card": first is None,
                })
            buckets[k] = norm

    # 按源轮转合并：否则排在前面的源会占满整页（实测"晴天"前 30 条全是 DJ 源）
    full = []
    idx = 0
    while True:
        took = False
        for k in ORDER:
            b = buckets.get(k) or []
            if idx < len(b):
                full.append(b[idx])
                took = True
        if not took:
            break
        idx += 1

    total = len(full)
    start = max(0, (pg - 1)) * limit
    return {"list": full[start:start + limit], "total": total,
            "allPage": max(1, -(-total // limit)) if limit else 1}


def api_play(q):
    src = (q.get("src") or [""])[0]
    flag = (q.get("flag") or [""])[0]
    sid = (q.get("id") or [""])[0]
    info = SPIDERS.get(src)
    if not info:
        return {"error": "源不存在: %s" % src}
    if not sid:
        return {"error": "缺少 id"}
    url, header, lyric, quality = _call_play(info["inst"], flag, sid)
    if not url:
        return {"error": "未获取到播放地址（可能无版权/需会员）"}
    return {"url": url, "header": header, "lyric": lyric, "quality": quality}


# --------------------------------------------------------------------------- #
#  排行榜（对应 TVBox 各 py 源的 homeContent 分类 / 小爱线路的精选榜单）
# --------------------------------------------------------------------------- #
# 小爱线路复刻旧「小爱音乐」的精选榜单（爱听音乐网 22a5.com）
_XIAOAI_BOARDS = [
    ("/list/top.html", "TOP热歌榜"),
    ("/list/new.html", "新歌榜"),
    ("/playtype/index.html", "歌单"),
    ("/albumlist/index.html", "新碟"),
    ("/radiolist/index.html", "电台"),
    ("/mvlist/oumei.html", "高清MV"),
    ("/singerlist/huayu/male/index/index.html", "华语男歌手"),
    ("/singerlist/huayu/girl/index/index.html", "华语女歌手"),
    ("/singerlist/oumei/male/index/index.html", "欧美男歌手"),
    ("/singerlist/oumei/girl/index/index.html", "欧美女歌手"),
    ("/singerlist/hanguo/male/index/index.html", "韩国男歌手"),
    ("/singerlist/hanguo/girl/index/index.html", "韩国女歌手"),
    ("/singerlist/ribrn/male/index/index.html", "日本男歌手"),
    ("/singerlist/ribrn/girl/index/index.html", "日本女歌手"),
]


# 爱听网「真·排行榜」（/list/*.html，共 34 个，实测全部返回 68 首可直接播放的歌曲）。
# 与上面的「目录类分类」（歌单/专辑/歌手/MV，需二次展开）区分开：
# 排行榜点歌即播，只应收录能直接出歌的榜。
_XIAOAI_RANKS = [
    ("/list/top.html", "TOP榜单"),
    ("/list/new.html", "新歌榜"),
    ("/list/hot.html", "网络红歌榜"),
    ("/list/douyin.html", "抖音热歌榜"),
    ("/list/kuaishou.html", "快手热歌榜"),
    ("/list/kuwo.html", "酷我飙升榜"),
    ("/list/kwyc.html", "酷我原创榜"),
    ("/list/ustop.html", "欧美金曲榜"),
    ("/list/jptop.html", "日本排行榜"),
    ("/list/krtop.html", "韩国排行榜"),
    ("/list/ygtop.html", "英国排行榜"),
    ("/list/yytop.html", "粤语金曲榜"),
    ("/list/ystop.html", "影视金曲榜"),
    ("/list/ktvtop.html", "KTV点唱榜"),
    ("/list/sctop.html", "说唱先锋榜"),
    ("/list/gfhot.html", "古风音乐榜"),
    ("/list/dytop.html", "电音热歌榜"),
    ("/list/hktop.html", "爱听电音榜"),
    ("/list/djwuqu.html", "DJ舞曲大全"),
    ("/list/vip.html", "会员喜爱榜"),
    ("/list/blhot.html", "80后热歌榜"),
    ("/list/wlhot.html", "网红新歌榜"),
    ("/list/ndtop.html", "音乐先锋榜"),
    ("/list/newzy.html", "综艺新歌榜"),
    ("/list/newacg.html", "ACG新歌榜"),
    ("/list/share.html", "音乐热评榜"),
    ("/list/cztop.html", "车载歌曲榜"),
    ("/list/jstop.html", "跑步健身榜"),
    ("/list/sqtop.html", "睡前放松榜"),
    ("/list/tqltop.html", "通勤路上榜"),
    ("/list/vlogtop.html", "Vlog必备榜"),
    ("/list/aytop.html", "熬夜修仙榜"),
    ("/list/bbtop.html", "宝宝哄睡榜"),
    ("/list/xrtop.html", "夏日畅爽榜"),
]


def _aiting_song_payload(inst, vod_id):
    """爱听音乐网歌曲页 → 免网络构造可播放载荷（与 py 源 detailContent 的产物完全一致）。"""
    m = re.search(r"/(song|mp3|radio|radiolist|radioplay)/([^/]+)\.html", vod_id or "")
    if not m:
        return None
    song_id = m.group(2)
    lrc_url = "https://www.22a5.com/plug/down.php?ac=music&lk=lrc&id=" + song_id
    try:
        return inst.e64("0@@@@" + vod_id + "|||" + lrc_url)
    except Exception:
        return None


# 爱听网非歌曲类条目：URL 前缀 → 类型。歌单/专辑/歌手/MV 只是「卡片」，
# 必须点进去再展开（/xiaoai/detail）；在列表层逐条 detailContent 会雪崩
# （一个歌手页 96 条 × 每条一次握手 = 几十秒，App 直接超时空白）。
_AITING_CARD_KINDS = [
    ("/playlist/", "playlist"),
    ("/album/", "album"),
    ("/singer/", "singer"),
    ("/mp4/", "mv"),
]


def _aiting_kind(vod_id):
    for pre, k in _AITING_CARD_KINDS:
        if pre in (vod_id or ""):
            return k
    return "card"


def _aiting_song_name(raw):
    """py 返回的曲名形如『林俊杰《美人鱼》』『大壮《我们不一样》[Mp3_Lrc]』
    『Golden Retriever - JAYLERR&BILLKIN』，拆成 (name, singer)。"""
    s = (raw or "").strip()
    s = re.sub(r"\[[^\]]*\]\s*$", "", s).strip()      # 去掉 [Mp3_Lrc] 之类后缀
    m = re.match(r"^(.*?)《(.*?)》", s)
    if m:
        return m.group(2).strip(), m.group(1).strip()
    if " - " in s:
        a, b = s.split(" - ", 1)
        return a.strip(), b.strip()
    return s, ""


def _aiting_song_name2(raw):
    """在 _aiting_song_name 基础上补一条：电台节目里 py 会把《》内外弄反
    （如『非常有声《1、我的26岁女房客 第1集 …》』→ name=非常有声 / singer=长节目名）。
    歌手名不会很长，判定歌手长度 > 40 而歌名 < 20 时交换。"""
    nm, singer = _aiting_song_name(raw)
    if singer and len(singer) > 40 and len(nm) < 20:
        return singer, nm
    return nm, singer


# 榜单歌曲缓存：(源~~分类~~页) -> (时间戳, 结果)。上游握手慢（8~10s），命中即秒开。
_SONGS_CACHE = {}
_SONGS_TTL = float(os.environ.get("LX_SONGS_TTL", "600"))  # 默认 10 分钟


def _board_songs_for(srcKey, type_id, page):
    """通用：某 py 源的某个分类（榜单）页 → 歌曲列表（TVBox 线路 /songs 与 小爱线路复用）。"""
    info = SPIDERS.get(srcKey)
    if not info:
        return []
    inst = info["inst"]
    try:
        with spider_lock():
            r = inst.categoryContent(type_id, page, False, {}) or {}
    except Exception as e:
        log("categoryContent 异常:", srcKey, repr(e))
        return []
    out = []
    for v in r.get("list", []):
        vod_id = str(v.get("vod_id") or "")
        if not vod_id:
            continue
        name = (v.get("vod_name") or "").strip()
        pic = (v.get("vod_pic") or "")
        if inst.getName() == "爱听音乐":
            payload = _aiting_song_payload(inst, vod_id)
            if payload:
                out.append({"id": payload, "name": name, "singer": "", "pic": pic,
                            "flag": "爱听音乐", "kind": "song"})
                continue
            # 歌单/专辑/歌手/MV：只回卡片（id 即 22a5 页面 URL），由 /xiaoai/detail 二次展开
            out.append({"id": vod_id, "name": name, "singer": "", "pic": pic,
                        "flag": "爱听音乐", "kind": _aiting_kind(vod_id)})
            continue
        # 通用兜底：detailContent 取歌（歌手卡等无直链时直接返回条目）
        try:
            with spider_lock():
                d2 = inst.detailContent([vod_id]) or {}
            vod = (d2.get("list") or [{}])[0]
            songs = _split_play_url(vod.get("vod_play_from"), vod.get("vod_play_url"))
            if songs:
                for s in songs:
                    out.append({"id": s["id"], "name": s["name"], "singer": "", "pic": pic,
                                "flag": s["flag"], "kind": "song"})
            else:
                out.append({"id": vod_id, "name": name, "singer": "", "pic": pic,
                            "flag": "", "kind": "card"})
        except Exception:
            continue
    return out


def api_boards(_q):
    """TVBox 线路：列出所有 py 源的分类（榜单），每个榜单编码为 <源key>~~<type_id>。"""
    out = []
    for k in ORDER:
        info = SPIDERS[k]
        try:
            r = info["inst"].homeContent(True) or {}
        except Exception:
            continue
        sname = info["name"]
        for c in r.get("class", []):
            tid = str(c.get("type_id") or "").strip()
            nm = str(c.get("type_name") or "").strip()
            if not tid or not nm:
                continue
            out.append({"id": "%s~~%s" % (k, tid), "name": "%s · %s" % (sname, nm)})
    return {"list": out}


def api_board_songs(q):
    """TVBox 线路：取某榜单的歌曲（url = <源key>~~<type_id>）。

    性能：上游（如 22a5）带人机验证握手，一次 categoryContent 实测 8~10s，
    App 侧等待过久会触发 Abort。这里按 (源,分类,页) 做 TTL 缓存，
    重复访问（切走再切回、翻页回看）直接命中，秒开。
    """
    raw = (q.get("url") or [""])[0].strip()
    page = int((q.get("page") or ["1"])[0] or 1)
    if not raw or "~~" not in raw:
        return {"error": "缺少或非法 url（应为 <源key>~~<type_id>）"}
    srcKey, _, type_id = raw.partition("~~")

    ck = "%s~~%s~~%d" % (srcKey, type_id, page)
    now = time.time()
    hit = _SONGS_CACHE.get(ck)
    if hit and now - hit[0] < _SONGS_TTL and hit[1]:
        log("缓存命中 /songs %s" % ck)
        return hit[1]

    songs = _board_songs_for(srcKey, type_id, page)
    result = {"list": songs, "total": len(songs), "limit": 100, "page": page}
    if songs:  # 空结果不缓存，避免上游抽风后长时间空白
        _SONGS_CACHE[ck] = (now, result)
    return result


def api_xiaoai_boards(_q):
    """小爱线路：精选爱听网榜单（id 已预编码为 <源key>~~<页面路径>）。"""
    if AITING_KEY is None:
        return {"list": []}
    return {"list": [{"id": "%s~~%s" % (AITING_KEY, tid), "name": nm} for tid, nm in _XIAOAI_BOARDS]}


def api_xiaoai_ranks(_q):
    """小爱线路排行榜：只返回能直接出歌的真榜单（34 个，点歌即播）。"""
    if AITING_KEY is None:
        return {"list": []}
    return {"list": [{"id": "%s~~%s" % (AITING_KEY, tid), "name": nm} for tid, nm in _XIAOAI_RANKS]}


def api_xiaoai_search(q):
    """小爱线路：仅在爱听网（22a5）内搜索。"""
    key = (q.get("key") or [""])[0].strip()
    page = int((q.get("page") or ["1"])[0] or 1)
    if not key:
        return {"list": [], "page": 1, "total": 0}
    if AITING_KEY is None:
        return {"list": [], "page": page, "total": 0}
    try:
        with spider_lock():
            data = SPIDERS[AITING_KEY]["inst"].searchContent(key, False, str(page)) or {}
    except Exception as e:
        return {"error": str(e)}
    out = []
    for it in data.get("list", []):
        url = (it.get("vod_id", "") or "").strip()
        name = (it.get("vod_name", "") or "").strip()
        if not name:
            continue
        singer = ""
        if " - " in name:
            a, b = name.split(" - ", 1)
            name, singer = a.strip(), b.strip()
        payload = _aiting_song_payload(SPIDERS[AITING_KEY]["inst"], url)
        out.append({
            "id": payload if payload else url,
            "name": name,
            "singer": singer,
            "pic": (it.get("vod_pic", "") or ""),
        })
    return {"list": out, "page": data.get("page", page), "total": data.get("total", len(out))}


def api_xiaoai_play(q):
    """小爱线路：取爱听网歌曲直链（id 为播放载荷或 22a5 歌曲页 URL）。"""
    sid = (q.get("id") or [""])[0].strip()
    if not sid:
        return {"error": "缺少 id"}
    if AITING_KEY is None:
        return {"error": "爱听网源未加载"}
    inst = SPIDERS[AITING_KEY]["inst"]
    # 22a5 歌曲页 URL：先经 detailContent 取播放载荷
    if sid.startswith("http"):
        try:
            with spider_lock():
                d = inst.detailContent([sid]) or {}
            vod = (d.get("list") or [{}])[0]
            songs = _split_play_url(vod.get("vod_play_from"), vod.get("vod_play_url"))
            if songs:
                sid = songs[0]["id"]
            else:
                return {"error": "未获取到播放地址"}
        except Exception as e:
            return {"error": str(e)}
    try:
        with spider_lock():
            r = inst.playerContent("", sid, []) or {}
    except Exception as e:
        return {"error": str(e)}
    url = _pick_url(r.get("url"))
    if not url:
        return {"error": "未获取到播放地址（可能无版权/需会员）"}
    header = r.get("header") or {}
    lrc = _extract_lyric(r, sid)
    return {"url": url, "header": header, "lrc": lrc}


def api_xiaoai_detail(q):
    """小爱线路：把歌单/专辑/歌手/MV 卡片展开成歌曲列表。

    url = 22a5 页面 URL（/songs 返回的卡片 id）。实测一次 detailContent
    0.2~2.3s（歌手页可展开 200+ 首），比在列表层逐条展开快两个数量级。
    """
    url = (q.get("url") or [""])[0].strip()
    limit = int((q.get("limit") or ["300"])[0] or 300)
    if not url:
        return {"error": "缺少 url"}
    if AITING_KEY is None:
        return {"error": "爱听网源未加载"}

    ck = "detail~~%s~~%d" % (url, limit)
    now = time.time()
    hit = _SONGS_CACHE.get(ck)
    if hit and now - hit[0] < _SONGS_TTL and hit[1].get("list"):
        log("缓存命中 /xiaoai/detail %s" % url)
        return hit[1]

    inst = SPIDERS[AITING_KEY]["inst"]
    try:
        with spider_lock():
            d = inst.detailContent([url]) or {}
    except Exception as e:
        log("xiaoai/detail 异常:", url, repr(e))
        return {"error": "detailContent 失败: %s" % e}
    vod = (d.get("list") or [{}])[0]
    songs = _split_play_url(vod.get("vod_play_from"), vod.get("vod_play_url"))
    pic = str(vod.get("vod_pic") or "")
    out = []
    for s in songs[:limit]:
        nm, singer = _aiting_song_name2(s.get("name"))
        if not nm:
            continue
        out.append({"id": s["id"], "name": nm, "singer": singer, "pic": pic, "kind": "song"})
    result = {"list": out, "total": len(out), "limit": limit,
              "name": str(vod.get("vod_name") or ""), "pic": pic}
    if out:
        _SONGS_CACHE[ck] = (now, result)
    return result


def api_xiaoai_test(_q):
    """小爱线路连接测试（与 /test 同风格，额外回报爱听网源是否就绪）。"""
    return {"ok": True, "name": "lx-xiaoai", "aiting": AITING_KEY is not None, "sources": len(ORDER),
            "time": int(time.time())}


# --------------------------------------------------------------------------- #
#  小窝(增强) / 小枸(增强)：/kw/*、/kg/*
#  App 侧用途：
#    /kw/search、/kg/search        设置页「连接测试」第 2 步
#    /kw/categories、/kg/categories  排行榜「歌手分类」板块列表
#    /kw/songs、/kg/songs          分类下的歌曲
#    /kw/play、/kg/play            直连取链失败时的服务端兜底
#  实现直接复用 sources/kuwo.py、sources/kugou.py（小爱线路同款，已验证）。
# --------------------------------------------------------------------------- #
def _src_module(name):
    """按需 import sources/ 下的函数式模块（kuwo / kugou）。"""
    import importlib
    if os.path.isdir(SOURCES_DIR) and SOURCES_DIR not in sys.path:
        sys.path.append(SOURCES_DIR)
    return importlib.import_module(name)


def _enhanced(kind, action, q):
    """统一分发 kw/kg 的 search / categories / songs / play。"""
    try:
        mod = _src_module("kuwo" if kind == "kw" else "kugou")
    except Exception as e:
        log("%s 模块加载失败: %s" % (kind, e))
        return {"error": "%s 蜘蛛模块加载失败：%s" % (kind, e)}

    def _first(k, d="1"):
        v = (q.get(k) or [d])[0]
        return v if v != "" else d

    try:
        if action == "search":
            key = _first("key", "")
            page = int(_first("page"))
            return mod.search(key, page=page)

        if action == "categories":
            cats = mod.artist_categories() or []
            return {"list": cats, "total": len(cats)}

        if action == "songs":
            cat = _first("cat", "")
            page = int(_first("page"))
            songs = mod.artist_songs(cat, page=page) or []
            return {"list": songs, "page": page, "total": len(songs)}

        if action == "play":
            sid = _first("id", "")
            name = _first("name", "")
            singer = _first("singer", "")
            if kind == "kw":
                return mod.play(sid, name=name, singer=singer)
            return mod.play(sid)
    except Exception as e:
        traceback.print_exc()
        return {"error": "%s/%s 失败：%s" % (kind, action, e)}
    return {"error": "未知动作: %s" % action}


def api_kw_search(q):
    return _enhanced("kw", "search", q)


def api_kw_categories(q):
    return _enhanced("kw", "categories", q)


def api_kw_songs(q):
    return _enhanced("kw", "songs", q)


def api_kw_play(q):
    return _enhanced("kw", "play", q)


def api_kg_search(q):
    return _enhanced("kg", "search", q)


def api_kg_categories(q):
    return _enhanced("kg", "categories", q)


def api_kg_songs(q):
    return _enhanced("kg", "songs", q)


def api_kg_play(q):
    return _enhanced("kg", "play", q)


ROUTES = {
    "/health": api_health,
    "/test": api_test,
    "/sources": api_sources,
    "/tags": api_tags,
    "/category": api_category,
    "/detail": api_detail,
    "/search": api_search,
    "/play": api_play,
    "/boards": api_boards,
    "/songs": api_board_songs,
    "/xiaoai/boards": api_xiaoai_boards,
    "/xiaoai/ranks": api_xiaoai_ranks,
    "/xiaoai/search": api_xiaoai_search,
    "/xiaoai/play": api_xiaoai_play,
    "/xiaoai/detail": api_xiaoai_detail,
    "/xiaoai/test": api_xiaoai_test,
    # 小窝(增强) / 小枸(增强)
    "/kw/search": api_kw_search,
    "/kw/categories": api_kw_categories,
    "/kw/songs": api_kw_songs,
    "/kw/play": api_kw_play,
    "/kg/search": api_kg_search,
    "/kg/categories": api_kg_categories,
    "/kg/songs": api_kg_songs,
    "/kg/play": api_kg_play,
}


# --------------------------------------------------------------------------- #
#  HTTP 服务（纯标准库）
# --------------------------------------------------------------------------- #
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "LX-TVBox-Gateway/1.0"

    def log_message(self, fmt, *args):  # 静音默认访问日志，错误照尽
        try:
            import time as _t
            print("[%s] %s %s" % (_t.strftime("%H:%M:%S"), self.command, self.path),
                  file=sys.stderr, flush=True)
        except Exception:
            pass

    def _send(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        try:
            self.wfile.write(data)
        except Exception:
            pass

    def _auth_ok(self, q):
        if not TOKEN:
            return True
        if (q.get("token") or [""])[0] == TOKEN:
            return True
        return self.headers.get("X-Token") == TOKEN

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type,X-Token")
        self.end_headers()

    def do_GET(self):
        try:
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if not self._auth_ok(q):
                return self._send(401, {"error": "未授权：token 不正确"})
            path = u.path.rstrip("/") or "/health"
            if path == "/reload":
                load_sources()
                _SONGS_CACHE.clear()   # 换了 py 源，旧榜单缓存立即失效
                return self._send(200, {"ok": True, "sources": len(ORDER),
                                        "list": [{"key": k, "name": SPIDERS[k]["name"]} for k in ORDER]})
            fn = ROUTES.get(path)
            if not fn:
                return self._send(404, {"error": "未知接口: %s" % path})
            self._send(200, fn(q))
        except Exception as e:
            traceback.print_exc()
            try:
                self._send(500, {"error": repr(e)})
            except Exception:
                pass

    do_POST = do_GET  # /reload 也允许 POST


def main():
    load_sources()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    log("LX TVBox 网关启动: http://0.0.0.0:%d  sources=%d" % (PORT, len(ORDER)))
    log("sources 目录: %s" % SOURCES_DIR)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
