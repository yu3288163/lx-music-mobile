# -*- coding: utf-8 -*-
"""
酷我(Kuwo) 服务端模块 —— 复刻酷我公开 API（免签为主）
=========================================================
接口来源（均为酷我公开、长期可用接口，无需会员/逆向 secret）：

- 搜索歌曲：https://search.kuwo.cn/r.s （免签，ft=music，返回 abslist）
- 歌手分类：http://www.kuwo.cn/api/www/artist/artistInfo?category=1..10
            （需 kw_token 头，任意一致值即可，参考 kuwoMusicApi 实现）
            category 映射：1=华语男 2=华语女 3=华语组合 4=日韩男 5=日韩女
            6=日韩组合 7=欧美男 8=欧美女 9=欧美组合 10=其他
- 歌手单曲：http://www.kuwo.cn/api/www/artist/artistMusic?artistid=
- 播放取链：https://antiserver.kuwo.cn/anti.s?type=convert_url&rid=MUSIC_{id}&format=mp3&response=url
            （免签，最稳，返回 {"url": "..."}）

对外提供：search / artist_categories / artist_songs / play
供 main.py 的 /kw/* 路由调用。
"""
import time
import json
import re
import urllib.request
import urllib.error
import urllib.parse

try:
    import kugou  # 同目录模块，跨源兜底用（kugou 不依赖 kuwo，无循环）
except Exception:  # noqa: BLE001
    kugou = None

_UA = ("Mozilla/5.0 (Linux; Android 12; Pixel 6) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/117.0.0.0 Mobile Safari/537.36")
_REF = "https://www.kuwo.cn/"

# 酷我 web 接口要求 kw_token（任意一致值即可，Cookie 与请求头需相同）
_KW_TOKEN = "lxmusic2024"


def _req_get(url, headers=None, timeout=20):
    h = {
        "User-Agent": _UA,
        "Accept": "application/json, text/plain, */*",
    }
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "ignore")
        raise RuntimeError(f"HTTP {e.code}: {raw[:300]}")
    try:
        return json.loads(raw)
    except Exception:
        raise RuntimeError(f"非 JSON 响应: {raw[:300]}")


def _kw_headers():
    return {
        "Referer": _REF,
        "Cookie": f"kw_token={_KW_TOKEN}",
        "kw_token": _KW_TOKEN,
    }


def _norm_pic(pic):
    pic = (pic or "").strip()
    if pic.startswith("//"):
        pic = "https:" + pic
    return pic


# ---------------- 搜索 ----------------
def search(key, page=1, pagesize=30):
    """搜索歌曲。GET https://search.kuwo.cn/r.s （免签）"""
    q = urllib.parse.quote(key)
    # pn 从 0 开始计数；pcjson=1 让接口返回标准 JSON（缺它返回单引号伪 JSON，解析必炸）
    url = (f"https://search.kuwo.cn/r.s?all={q}&ft=music&itemset=web_2013"
           f"&client=kt&pn={max(0, page - 1)}&rn={pagesize}&rformat=json&encoding=utf8&pcjson=1")
    j = _req_get(url)
    arr = j.get("abslist") or []
    out = []
    for it in arr:
        rid = (it.get("MUSICRID") or "").replace("MUSIC_", "").strip()
        if not rid:
            continue
        name = (it.get("NAME") or it.get("SONGNAME") or "").strip()
        singer = (it.get("ARTIST") or "").strip()
        album = (it.get("ALBUM") or "").strip()
        pic = _norm_pic(it.get("pic") or it.get("hts_MARCHINFO_pic") or "")
        out.append({"id": rid, "name": name, "singer": singer, "album": album, "pic": pic})
    total = j.get("TOTAL")
    try:
        total = int(total)
    except Exception:
        total = len(out)
    return {"list": out, "page": page, "total": total}


# 歌手分类矩阵（语种×性别），与 TVBox 酷我一致
# category 取值 1..10 直接对应酷我 artistInfo 接口
_CAT = [
    ("1", "华语男歌手"), ("2", "华语女歌手"), ("3", "华语组合歌手"),
    ("4", "日韩男歌手"), ("5", "日韩女歌手"), ("6", "日韩组合歌手"),
    ("7", "欧美男歌手"), ("8", "欧美女歌手"), ("9", "欧美组合歌手"),
    ("10", "其他歌手"),
]


def artist_categories():
    """返回板块列表：每个 (语种×性别) 一个板块。"""
    return [{"id": f"cat_{cid}", "name": cname} for cid, cname in _CAT]


def _list_singers(cat, page=1, pagesize=30):
    """取某分类下热门歌手。GET wapi.kuwo.cn/api/www/artist/artistInfo?category=
    注意：www.kuwo.cn 现在对该接口返回 {"success":false,"message":"The request is illegal!"}，
    必须用 wapi.kuwo.cn（与内置酷我源同主机）；歌手数组在 data.artistList。
    另：必须走 https —— 纯 http 会被环境里的 http_proxy 拦成 403（实测本机如此）。"""
    url = (f"https://wapi.kuwo.cn/api/www/artist/artistInfo?category={cat}"
           f"&prefix=&pn={page}&rn={pagesize}")
    j = _req_get(url, headers=_kw_headers())
    d = j.get("data") or {}
    singers = d.get("artistList") or d.get("list") or d.get("artistlist") or []
    out = []
    for s in singers:
        aid = s.get("artistid") or s.get("id")
        if not aid:
            continue
        nm = (s.get("name") or "").strip()
        pic = _norm_pic(s.get("pic"))
        out.append({"id": str(aid), "name": nm, "pic": pic})
    return out


def _singer_songs(artistid, page=1, pagesize=30):
    """取某歌手单曲。GET wapi.kuwo.cn/api/www/artist/artistMusic?artistid=
    注意：同 _list_singers，必须用 wapi.kuwo.cn + https；歌曲数组在 data.list。"""
    url = (f"https://wapi.kuwo.cn/api/www/artist/artistMusic?artistid={artistid}"
           f"&rn={pagesize}&pn={page}")
    j = _req_get(url, headers=_kw_headers())
    d = j.get("data") or {}
    arr = d.get("list") or d.get("musiclist") or []
    out = []
    for it in arr:
        rid = str(it.get("musicrid") or it.get("rid") or "").replace("MUSIC_", "").strip()
        if not rid:
            continue
        name = (it.get("name") or it.get("songname") or "").strip()
        singer = (it.get("artist") or it.get("singer") or "").strip()
        album = (it.get("album") or it.get("albumname") or "").strip()
        pic = _norm_pic(it.get("pic"))
        out.append({"id": rid, "name": name, "singer": singer, "album": album, "pic": pic})
    return out


def artist_songs(cat_id, page=1):
    """
    板块(cat_<n>) → 该分类热门歌曲。
    聚合该分类下前若干热门歌手的单曲，返回歌曲列表。
    """
    try:
        _, cat = cat_id.split("_")
    except Exception:
        cat = "1"
    singers = []
    for pg in (1, 2):
        singers += _list_singers(cat, page=pg, pagesize=30)
        if len(singers) >= 12:
            break
    singers = singers[:12]
    out = []
    for sg in singers:
        try:
            out += _singer_songs(sg["id"], page=1, pagesize=20)
        except Exception:
            continue
        if len(out) >= 60:
            break
    return out


def play(rid, name="", singer=""):
    """取播放直链（多级兜底，2026-10-06 重写）。

    背景：anti.s 对 VIP 歌（凤凰传奇正版等热门歌）一律返回同一个
    181521 字节的 11 秒试听片段（URL 路径含 nf/resource），免费接口
    无法拿到 VIP 原曲完整版。因此必须探测+兜底：

      1) anti.s 本 rid → Range 探测大小，>= 500KB 视为完整 → 直接用
      2) 跨源酷狗搜「name singer」→ 找同歌免费完整版（原曲名优先）
      3) 酷我搜索结果里的其他版本（DJ版/广场舞版/翻唱版常有免费完整）
      4) 酷狗 60 秒试听（tracker IsFreePart，至少是原曲）
      5) 最后才回退 anti.s 的 11 秒试听
    """
    rid = str(rid).replace("MUSIC_", "").strip()
    kw_trial = _anti_s(rid)
    if kw_trial and _probe_size(kw_trial) >= _FULL_MIN:
        return {"url": kw_trial, "header": {"Referer": _REF}}

    # ---- VIP/试听：依次找完整版 ----
    if name:
        p = _cross_kugou_full(name, singer)
        if p:
            return p
        p = _kw_alternate_full(name, singer, rid)
        if p:
            return p
        p = _kugou_trial(name, singer)
        if p:
            return p

    if kw_trial:
        return {"url": kw_trial, "header": {"Referer": _REF}}
    raise RuntimeError(f"未返回播放地址: rid={rid}")


# ---------------- 试听检测与多级兜底 ----------------
_FULL_MIN = 500 * 1024  # 完整歌至少 500KB（11s 试听固定 181521B）
_ANTI_S = "https://antiserver.kuwo.cn/anti.s?type=convert_url&rid=MUSIC_{rid}&format=mp3&response=url"


def _probe_size(url, referer=_REF, timeout=10):
    """Range 0-1 探测直链总大小。返回字节数；失败返回 -1。"""
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": _UA, "Referer": referer, "Range": "bytes=0-1"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            cr = r.headers.get("Content-Range", "")
            if cr and "/" in cr:
                try:
                    return int(cr.rsplit("/", 1)[1])
                except Exception:
                    return 0
            cl = r.headers.get("Content-Length", "")
            return int(cl) if cl.isdigit() else 0
    except Exception:
        return -1


def _anti_s(rid):
    try:
        req = urllib.request.Request(
            _ANTI_S.format(rid=rid), headers={"User-Agent": _UA, "Referer": _REF})
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read().decode("utf-8", "ignore").strip()
        return raw if raw.startswith("http") else ""
    except Exception:
        return ""


def _norm_name(s):
    """歌名归一化：去括号内容/空白/标点，用于同曲匹配。"""
    s = re.sub(r"[\(（【\[].*?[\)）\]】]", "", s or "")
    return re.sub(r"[\s\-—_,，。.·・]+", "", s).lower()


def _cross_kugou_full(name, singer):
    """跨源酷狗：搜「name singer」，找探测为完整(>=500KB 且非试听)的版本。
    原曲名完全匹配的候选优先。返回 play dict 或 None。"""
    if kugou is None:
        return None
    try:
        r = kugou.search(f"{name} {singer}".strip(), 1, 10)
    except Exception:
        return None
    cands = r.get("list") or []
    key = _norm_name(name)
    cands.sort(key=lambda c: 0 if _norm_name(c.get("name", "")) == key else 1)
    frag = (singer or "")[:2]
    for c in cands[:6]:
        if frag and frag not in (c.get("singer", "") or ""):
            continue
        try:
            p = kugou.play(c["id"])
        except Exception:
            continue
        u = (p.get("url") or "").strip()
        if not u or p.get("free_part"):
            continue  # 60s 试听不算完整版
        if _probe_size(u, referer="https://www.kugou.com/") >= _FULL_MIN:
            return {"url": u, "header": p.get("header") or {"Referer": "https://www.kugou.com/"}}
    return None


def _kw_alternate_full(name, singer, exclude_rid):
    """酷我同曲替代版本：搜索结果里逐个 anti.s + 探测，取第一个完整版。"""
    try:
        r = search(f"{name} {singer}".strip(), 1, 15)
    except Exception:
        return None
    cands = [c for c in (r.get("list") or []) if str(c.get("id")) != str(exclude_rid)]
    key = _norm_name(name)
    cands.sort(key=lambda c: 0 if _norm_name(c.get("name", "")) == key else 1)
    frag = (singer or "")[:2]
    for c in cands[:6]:
        if frag and frag not in (c.get("singer", "") or ""):
            continue
        u = _anti_s(c["id"])
        if u and _probe_size(u) >= _FULL_MIN:
            return {"url": u, "header": {"Referer": _REF}}
    return None


def _kugou_trial(name, singer):
    """酷狗 60 秒试听兜底（原曲，至少比 11 秒强）。"""
    if kugou is None:
        return None
    try:
        r = kugou.search(f"{name} {singer}".strip(), 1, 10)
    except Exception:
        return None
    key = _norm_name(name)
    cands = r.get("list") or []
    cands.sort(key=lambda c: 0 if _norm_name(c.get("name", "")) == key else 1)
    frag = (singer or "")[:2]
    for c in cands[:3]:
        if frag and frag not in (c.get("singer", "") or ""):
            continue
        try:
            p = kugou.play(c["id"])
        except Exception:
            continue
        u = (p.get("url") or "").strip()
        if u:
            return {"url": u, "header": p.get("header") or {}}
    return None
