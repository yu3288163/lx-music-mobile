# -*- coding: utf-8 -*-
"""
酷狗(Kugou) 服务端模块 —— 复刻酷狗官方 API（公开稳定 MD5 签名）
=========================================================
严格依据 xygodcyx/KuGouMusicApi 的请求构造（util/request.js + util/helper.js）：
  - 公共参数（注入为 query）：dfid / mid / uuid / appid / clientver / userid / clienttime
  - 签名：
      android: md5( OIlwieks28dk2k092lksi2UIkp + sorted(key=value) + data + OIlwieks... )
        - GET：data = ""（空串）
        - POST：data = JSON.stringify(body)
      key 字段（POST body 内）：signParamsKey(t)
        = md5( appid + OIlwieks28dk2k092lksi2UIkp + clientver + t )
        - 注意：play 接口的 t = Date.now()（毫秒）；singer 接口 t = 秒
签名盐值均为酷狗公开常量，接口稳定，不依赖逆向 secret。

对外提供：search / artist_categories / artist_songs / play
供 main.py 的 /kg/* 路由调用。
"""
import time
import json
import hashlib
import urllib.request
import urllib.error
import urllib.parse

APPID = 1005
CLIENTVER = 12329
ANDROID_SALT = "OIlwieks28dk2k092lksi2UIkp"
WEB_SALT = "NVPh5oo715z5DIWAeQlhMDsWXXQV4hwt"

_UA = ("Mozilla/5.0 (Linux; Android 12; Pixel 6) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/117.0.0.0 Mobile Safari/537.36")
_REF = "https://www.kugou.com/"


def _md5(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def _common(clienttime_ms=None):
    """注入到 query 的默认公共参数（与 createRequest 的 defaultParams 一致）。"""
    dfid = "-"
    mid = _md5(dfid)
    uuid = _md5(dfid + mid)
    return {
        "dfid": dfid,
        "mid": mid,
        "uuid": uuid,
        "appid": APPID,
        "clientver": CLIENTVER,
        "userid": 0,
        "clienttime": int(time.time()),
    }


def _sig_android(params, data=""):
    """md5( salt + sorted(key=value) + (data||'') + salt )"""
    s = "".join(f"{k}={params[k]}" for k in sorted(params))
    return _md5(ANDROID_SALT + s + (data if data else "") + ANDROID_SALT)


def _sig_key(t):
    """signParamsKey(t) = md5( appid + salt + clientver + t )"""
    return _md5(f"{APPID}{ANDROID_SALT}{CLIENTVER}{t}")


def _body_sig_and_query(common, body_dict):
    """POST：query = common + signature；body = body_dict。
    签名 = md5(salt + sorted(common) + json(body_dict) + salt)。"""
    body = json.dumps(body_dict, separators=(",", ":"), ensure_ascii=False)
    sig = _sig_android(common, body)
    qp = dict(common)
    qp["signature"] = sig
    return body, qp


def _req(method, url, params=None, body_dict=None, headers=None, timeout=20):
    """迷你请求器：注入公共参数 + 签名，返回解析后的 dict。"""
    common = _common()
    h = {
        "User-Agent": _UA,
        "Referer": _REF,
        "Accept": "application/json, text/plain, */*",
        "dfid": common["dfid"],
        "clienttime": str(common["clienttime"]),
        "mid": common["mid"],
    }
    if headers:
        h.update(headers)

    if method.upper() == "GET":
        allp = dict(common)
        allp.update(params or {})
        allp = {k: ("" if v is None else v) for k, v in allp.items()}
        sig = _sig_android(allp, "")
        allp["signature"] = sig
        query = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in allp.items())
        req = urllib.request.Request(f"{url}?{query}", headers=h, method="GET")
    else:
        body, qp = _body_sig_and_query(common, body_dict or {})
        query = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in qp.items())
        req = urllib.request.Request(
            f"{url}?{query}",
            data=body.encode("utf-8"),
            headers={**h, "Content-Type": "application/json"},
            method="POST",
        )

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


# ---------------- 搜索 ----------------
def search(key, page=1, pagesize=30):
    """搜索歌曲。GET https://complexsearch.kugou.com/v6/search/complex"""
    url = "https://complexsearch.kugou.com/v6/search/complex"
    params = {
        "platform": "AndroidFilter",
        "keyword": key,
        "page": page,
        "pagesize": pagesize,
        "cursor": 0,
    }
    j = _req("GET", url, params=params)
    d = j.get("data", {}) or {}
    arr = d.get("lists") or d.get("list") or d.get("song_list") or []
    # 综合搜索返回两层：data.lists[0].lists 才是真实歌曲数组
    if arr and isinstance(arr[0], dict) and isinstance(arr[0].get("lists"), list):
        arr = arr[0]["lists"]
    out = []
    for it in arr:
        h = (it.get("FileHash") or it.get("hash") or "").strip()
        if not h:
            continue
        name = (it.get("SongName") or it.get("songname") or "").strip()
        singer = (it.get("SingerText") or it.get("SingerName") or it.get("singername") or "").strip()
        album = (it.get("AlbumName") or it.get("albumname") or "").strip()
        pic = (it.get("ImageUrl") or it.get("album_img") or it.get("img") or "").strip()
        if pic.startswith("//"):
            pic = "https:" + pic
        out.append({"id": h, "name": name, "singer": singer, "album": album, "pic": pic})
    return {"list": out, "page": page, "total": d.get("total", len(out))}


# 歌手分类矩阵：type(语种) × sextype(性别)。与 TVBox 酷狗一致
_CAT_TYPES = [("1", "华语"), ("2", "欧美"), ("3", "日韩"), ("4", "其他")]
_CAT_SEX = [("1", "男"), ("2", "女"), ("3", "组合")]


def artist_categories():
    """返回板块列表：每个 (语种×性别) 一个板块。"""
    out = []
    for tid, tname in _CAT_TYPES:
        for sid, sname in _CAT_SEX:
            out.append({"id": f"cat_{tid}_{sid}", "name": f"{tname}{sname}歌手"})
    return out


def _list_singers(type_, sex, page=1, pagesize=30, hotsize=200):
    """取某分类下热门歌手。GET https://gateway.kugou.com/ocean/v6/singer/list"""
    url = "https://gateway.kugou.com/ocean/v6/singer/list"
    params = {
        "hotsize": hotsize,
        "musician": 0,
        "sextype": sex,
        "showtype": 2,
        "type": type_,
        "page": page,
        "pagesize": pagesize,
    }
    j = _req("GET", url, params=params)
    d = j.get("data", {}) or {}
    # 结构：data.info[].singer[]
    info = d.get("info") or []
    singers = []
    for group in info:
        singers += (group.get("singer") or [])
    out = []
    for s in singers:
        aid = s.get("singerid") or s.get("author_id") or s.get("id")
        if not aid:
            continue
        nm = s.get("singername") or s.get("author_name") or s.get("name") or ""
        pic = s.get("imgurl") or s.get("img") or s.get("singerimg") or s.get("pic") or ""
        if pic.startswith("//"):
            pic = "https:" + pic
        pic = pic.replace("{size}", "400")  # 占位符替换成实际尺寸
        out.append({"id": str(aid), "name": nm, "pic": pic})
    return out


def _singer_songs(author_id, page=1, pagesize=30, sort="hot"):
    """取某歌手单曲。POST https://openapi.kugou.com/kmr/v1/audio_group/author"""
    url = "https://openapi.kugou.com/kmr/v1/audio_group/author"
    clienttime = int(time.time())
    body = {
        "appid": APPID,
        "clientver": CLIENTVER,
        "mid": _md5("-"),
        "clienttime": clienttime,
        "key": _sig_key(clienttime),
        "author_id": author_id,
        "pagesize": pagesize,
        "page": page,
        "sort": 1 if sort == "hot" else 2,
        "area_code": "all",
    }
    headers = {"x-router": "openapi.kugou.com", "kg-tid": "220"}
    j = _req("POST", url, body_dict=body, headers=headers)
    d = j.get("data", {}) or {}
    if isinstance(d, list):
        arr = d  # 接口改版：data 直接是歌曲数组（旧版是 {"audio_list": [...]}）
    else:
        arr = d.get("audio_list") or d.get("list") or d.get("songs") or []
    out = []
    for it in arr:
        h = (it.get("hash") or it.get("audio_hash") or "").strip()
        if not h:
            continue
        name = (it.get("audio_name") or it.get("songname") or it.get("name") or "").strip()
        singer = (it.get("singername") or it.get("author_name") or "").strip()
        album = (it.get("album_name") or it.get("albumname") or "").strip()
        pic = (it.get("img") or it.get("album_img") or "").strip()
        if pic.startswith("//"):
            pic = "https:" + pic
        out.append({"id": h, "name": name, "singer": singer, "album": album, "pic": pic})
    return out


def artist_songs(cat_id, page=1):
    """
    板块(cat_<type>_<sex>) → 该分类热门歌曲。
    聚合该分类下前若干热门歌手的单曲，返回歌曲列表（缓存由 main.py 负责）。
    """
    try:
        _, t, s = cat_id.split("_")
    except Exception:
        t, s = "1", "1"
    singers = []
    for pg in (1, 2):
        singers += _list_singers(t, s, page=pg, pagesize=30)
        if len(singers) >= 12:
            break
    singers = singers[:12]
    out = []
    for sg in singers:
        try:
            out += _singer_songs(sg["id"], page=1, pagesize=20, sort="hot")
        except Exception:
            continue
        if len(out) >= 60:
            break
    return out


def _probe_size(url, referer=None, timeout=10):
    """Range 0-1 探测直链可用性与总大小。
    返回字节数；HTTP 403（VIP 死链）/异常返回 -1。"""
    try:
        h = {"User-Agent": _UA, "Range": "bytes=0-1"}
        if referer:
            h["Referer"] = referer
        req = urllib.request.Request(url, headers=h)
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


_FULL_MIN = 500 * 1024  # 完整歌至少 500KB


def play(hash_):
    """取播放直链（两级策略+探测校验，2026-10-06 重写）：
    1) 免费歌：m.kugou.com getSongInfo 直接返回全长直链（探测 >=500KB 才采用）；
       VIP 歌的 getSongInfo 也会给 url，但那是付费保护死链（实测 403），必须探测拦截；
    2) 死链/试听：tracker.kugou.com/v5/url（IsFreePart=1，signKey 签名）返回 60s 试听直链，
       返回时带 free_part=True 标记，供跨源兜底逻辑识别。
    注意：kmr.service.kugou.com/v1/audio/audio 只回元数据不含 url，勿再用。"""
    hash_ = str(hash_).strip()

    # ---- 第 1 级：getSongInfo（免费歌直出全长）----
    info = {}
    try:
        u1 = f"https://m.kugou.com/app/i/getSongInfo.php?cmd=playInfo&hash={hash_}"
        req1 = urllib.request.Request(u1, headers={"User-Agent": _UA, "Referer": "https://m.kugou.com/"})
        with urllib.request.urlopen(req1, timeout=15) as r:
            info = json.loads(r.read().decode("utf-8", "ignore"))
        direct = (info.get("url") or "").strip()
        if direct.startswith("http") and _probe_size(direct, referer="https://m.kugou.com/") >= _FULL_MIN:
            return {"url": direct, "header": {"Referer": _REF}, "free_part": False}
    except Exception:
        pass

    # ---- 第 2 级：tracker v5/url（VIP 试听，IsFreePart=1）----
    album_id = info.get("albumid") or 0
    clienttime = int(time.time())
    mid = _md5("-")
    common = {
        "dfid": "-", "mid": mid, "uuid": _md5("-" + mid),
        "appid": APPID, "clientver": CLIENTVER, "userid": 0, "clienttime": clienttime,
    }
    params = {
        "album_audio_id": 0, "area_code": 1, "hash": hash_, "vipType": 0, "vipToken": "",
        "behavior": "play", "pid": 2, "cmd": 26, "version": 9541, "pidversion": 3001,
        "IsFreePart": 1, "album_id": album_id, "ssa_flag": "is_from_track",
        "page_id": 151369488, "quality": 128,
        "ppage_id": "463467626,350369493,788954147",
        "cdnBackup": 1, "kcard": 0, "module": "collection",
    }
    qp = dict(common)
    qp.update(params)
    # key = md5(hash + 盐 + appid + mid + userid)（signKey，固定盐 57ae12eb...）
    qp["key"] = _md5(f"{hash_}57ae12eb6890223e355ccfcb74edf70d{APPID}{mid}0")
    qp["signature"] = _sig_android(qp, "")
    query = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in qp.items())
    u2 = f"https://tracker.kugou.com/v5/url?{query}"
    req2 = urllib.request.Request(u2, headers={"User-Agent": _UA, "Referer": _REF})
    with urllib.request.urlopen(req2, timeout=15) as r:
        j2 = json.loads(r.read().decode("utf-8", "ignore"))
    arr = j2.get("url") or j2.get("backupUrl") or []
    if j2.get("status") == 1 and arr and str(arr[0]).startswith("http"):
        return {"url": arr[0], "header": {"Referer": _REF}, "free_part": True}
    raise RuntimeError(f"未返回播放地址(status={j2.get('status')})")
