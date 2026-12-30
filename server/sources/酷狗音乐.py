# -*- coding: utf-8 -*-
"""酷狗音乐 —— 适配器：把小爱服务器原版的 kugou.py（纯函数模块）包成 DrPY/TVBox Spider。

kugou.py 原样不动（复刻酷狗官方 API：MD5 签名、VIP 死链 Range 探测、60s 试听兜底），
本文件只做协议转换，让网关能像加载其他 py 源一样加载它：
  homeContent      → 歌手板块（语种×性别，与旧 /kg/categories 一致）
  categoryContent  → 板块下的歌手卡片（2026-10-24 改：原来是聚合歌曲卡片，
                     点一张卡片只能看到 1 首歌；现在歌手作卡片，详情出该歌手单曲）
  detailContent    → 歌手卡片→该歌手热门单曲；单曲卡片→自身
  searchContent    → 搜索（旧 /kg/search）
  playerContent    → 取链（旧 /kg/play，自带 Referer）
歌曲 id 统一编码为 base64url(JSON{hash,name,singer,pic})，detail/play 都能自解析。
歌手卡片 id 编码为 base64url(JSON{a:author_id,n:name,p:pic})。
"""
import base64
import json
import re

from base.spider import Spider
import kugou


def _enc(obj):
    return base64.urlsafe_b64encode(
        json.dumps(obj, ensure_ascii=False).encode("utf-8")).decode().rstrip("=")


def _dec(sid):
    return json.loads(base64.urlsafe_b64decode(sid + "=" * (-len(sid) % 4)))


def _title(name, singer):
    name = (name or "").strip()
    singer = (singer or "").strip()
    t = "%s - %s" % (name, singer) if singer else name
    # vod_play_url 用 $/# 作分隔符，歌名里出现会被拆错条目（py 同样会剔除）
    return re.sub(r"[$#]", "", t)


def _artist_songs_all(aid, max_pages=10, cap=300):
    """歌手全部单曲：最多翻 max_pages 页 ×30 首、封顶 cap 首，空页即止。
    与酷我适配器同一策略（酷我那边是对齐 yy/[音]酷我.py 的 _get_artist_songs）；
    只调用 kugou._singer_songs，不动 kugou.py 本身。"""
    songs = []
    for pg in range(1, max_pages + 1):
        try:
            batch = kugou._singer_songs(aid, page=pg, pagesize=30, sort="hot")
        except Exception:
            break
        if not batch:
            break
        songs.extend(batch)
        if len(songs) >= cap:
            break
    return songs[:cap]


class Spider(Spider):
    def getName(self):
        return "酷狗音乐"

    def init(self, extend=""):
        pass

    def homeContent(self, filter):
        classes = [{"type_id": c["id"], "type_name": c["name"]}
                   for c in kugou.artist_categories()]
        return {"class": classes}

    def _song_vod(self, s):
        sid = _enc({"h": s["id"], "n": s.get("name", ""),
                    "s": s.get("singer", ""), "p": s.get("pic", "")})
        nm = _title(s.get("name"), s.get("singer"))
        return {
            "vod_id": sid,
            "vod_name": nm,
            "vod_pic": s.get("pic", ""),
            "vod_remarks": s.get("album", ""),
            "vod_play_from": "酷狗",
            "vod_play_url": "%s$%s" % (nm, sid),
        }

    def _singer_vod(self, s):
        return {
            "vod_id": _enc({"a": s["id"], "n": s.get("name", ""), "p": s.get("pic", "")}),
            "vod_name": s.get("name", ""),
            "vod_pic": s.get("pic", ""),
            "vod_remarks": "歌手",
        }

    def categoryContent(self, tid, pg, filter, extend):
        """分类页：歌手卡片。酷狗歌手接口一次返回全量（page 参数不生效），取前 30。"""
        try:
            _, t, sx = tid.split("_")
        except Exception:
            t, sx = "1", "1"
        try:
            singers = kugou._list_singers(t, sx, page=1, pagesize=30)
        except Exception:
            singers = []
        return {"list": [self._singer_vod(s) for s in singers[:30]],
                "page": int(pg), "pagecount": 1,
                "limit": 30, "total": len(singers)}

    def detailContent(self, ids):
        out = []
        for sid in ids or []:
            try:
                o = _dec(sid)
            except Exception:
                continue
            if "a" in o:
                # 歌手卡片 → 该歌手的热门单曲（翻页取全量，封顶 300）
                songs = _artist_songs_all(o["a"])
                if not songs:
                    continue
                urls = ["%s$%s" % (_title(s.get("name"), s.get("singer")),
                                   _enc({"h": s["id"], "n": s.get("name", ""),
                                         "s": s.get("singer", ""), "p": s.get("pic", "")}))
                        for s in songs]
                out.append({
                    "vod_id": sid,
                    "vod_name": o.get("n") or "歌手",
                    "vod_pic": o.get("p", ""),
                    "vod_remarks": "歌曲 : %d首" % len(songs),
                    "vod_play_from": "酷狗",
                    "vod_play_url": "#".join(urls),
                })
                continue
            # 单曲卡片（搜索结果）→ 详情即自身
            nm = _title(o.get("n"), o.get("s"))
            out.append({
                "vod_id": sid,
                "vod_name": nm,
                "vod_pic": o.get("p", ""),
                "vod_remarks": "",
                "vod_play_from": "酷狗",
                "vod_play_url": "%s$%s" % (nm, sid),
            })
        return {"list": out}

    def searchContent(self, key, quick, pg=1):
        r = kugou.search(key, int(pg))
        vods = []
        for s in r.get("list") or []:
            v = self._song_vod(s)
            v["vod_actor"] = s.get("singer", "")
            vods.append(v)
        return {"list": vods, "page": int(pg), "total": r.get("total") or len(vods)}

    def playerContent(self, flag, id, vipFlags):
        o = _dec(id)
        p = kugou.play(o["h"])
        return {
            "url": p.get("url", ""),
            "header": p.get("header") or {"Referer": "https://www.kugou.com/"},
            "parse": 0,
        }
