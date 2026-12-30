#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TVBox 网关全源功能回归：search / tags / category / detail / play / lyric

用法（在你电脑上跑，不用传到 NAS）：
  python test_gateway.py [关键词] [网关地址]
  例：python test_gateway.py 晴天                       # 测本机网关 127.0.0.1:8899
      python test_gateway.py 晴天 http://192.168.1.5:8899   # 测 NAS 上的网关
  也可以 set LX_BASE=http://飞牛IP:8899 后用第 1 种形式。
依赖：仅 Python 标准库。会真实下载每个源前 2KB 音频来验证可播。
"""
import json
import os
import sys
import urllib.request
import urllib.parse
import urllib.error
import time

# 地址优先级：环境变量 LX_BASE > 第 2 个命令行参数 > 本地默认
#   本地自测：   python test_gateway.py 晴天
#   测 NAS：     python test_gateway.py 晴天 http://飞牛IP:8899
#   或：         set LX_BASE=http://飞牛IP:8899 && python test_gateway.py 晴天
BASE = (os.environ.get('LX_BASE') or (sys.argv[2] if len(sys.argv) > 2 else 'http://127.0.0.1:8899')).rstrip('/')
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(path, timeout=40):
    url = BASE + path
    t0 = time.time()
    try:
        with opener.open(url, timeout=timeout) as r:
            raw = r.read()
            try:
                data = json.loads(raw.decode('utf-8', 'replace'))
            except Exception:
                data = {'_raw': raw[:200].decode('utf-8', 'replace')}
            return data, round((time.time() - t0) * 1000)
    except urllib.error.HTTPError as e:
        return {'_http_error': e.code, '_body': e.read()[:200].decode('utf-8', 'replace')}, round((time.time() - t0) * 1000)
    except Exception as e:
        return {'_error': str(e)}, round((time.time() - t0) * 1000)


def b64url(s):
    import base64
    return base64.urlsafe_b64encode(s.encode('utf-8')).decode('ascii').rstrip('=')


def enc(src, flag, sid):
    return 'tvbox~%s~%s' % (src, b64url(json.dumps({'f': flag or '', 'i': sid or ''}, ensure_ascii=False)))


KEYWORD = sys.argv[1] if len(sys.argv) > 1 else '晴天'

print('=' * 78)
print('TVBox 网关全源回归  keyword=%s  base=%s' % (KEYWORD, BASE))
print('=' * 78)

# ---------- 1. /health + /sources ----------
h, ms = get('/health')
print('[health] %s %sms  -> %s' % ('OK' if h.get('ok') else 'FAIL', ms, json.dumps(h, ensure_ascii=False)))
srcs, ms = get('/sources')
src_list = srcs.get('list', [])
print('[sources] %d 个  %sms' % (len(src_list), ms))
for s in src_list:
    print('    %-4s %s' % (s.get('key'), s.get('name')))
if not src_list:
    print('!! 没有可用源，终止')
    sys.exit(1)

# ---------- 2. /search 跨源聚合 ----------
d, ms = get('/search?key=%s&pg=1&limit=30' % urllib.parse.quote(KEYWORD))
sl = d.get('list', [])
print('\n[search] %d 条  %sms  total=%s allPage=%s' % (len(sl), ms, d.get('total'), d.get('allPage')))
by_src = {}
for it in sl:
    by_src.setdefault(it.get('srcName') or it.get('src'), []).append(it)
for k, v in by_src.items():
    print('    %-8s %d 条  例: %s' % (k, len(v), (v[0].get('name') or '')[:20]))
if not sl:
    print('!! 搜索为空 —— 异常')

# ---------- 3. /tags ----------
t, ms = get('/tags')
tags = t.get('tags', [])
print('\n[tags] %sms  分组数=%d' % (ms, len(tags)))
first_tag = None
for tg in tags:
    lst = tg.get('list', [])
    print('    源组 %-8s 分类数=%d  %s' % (tg.get('name'), len(lst),
          ', '.join('%s' % x.get('name') for x in lst[:6])))
    if lst and not first_tag:
        first_tag = (lst[0].get('parent_id'), lst[0].get('id'))

# ---------- 4. /category 每个源取第一个分类 ----------
print('\n' + '-' * 78)
print('[category] 逐源取分类（最多试 3 个分类，取第一个有内容的）')
cat_ok = []
for tg in tags:
    lst = tg.get('list', [])
    if not lst:
        print('    %-8s 无分类，跳过' % tg.get('name'))
        continue
    src = lst[0].get('parent_id')
    picked = None
    probe = []
    for cdef in lst[:3]:
        tid_full = cdef.get('id')            # 形如 s0~ablum_i1
        tid = tid_full.split('~', 1)[1] if '~' in str(tid_full) else tid_full
        c, ms = get('/category?src=%s&tid=%s&pg=1' % (
            urllib.parse.quote(str(src)), urllib.parse.quote(str(tid))), timeout=45)
        cl = c.get('list', [])
        probe.append('%s->%d张/%sms' % (str(tid)[:10], len(cl), ms))
        if cl and not picked:
            picked = (tid, cl[0], ms)
    print('    %-8s %s  %s' % (tg.get('name'), '  '.join(probe),
          ('✔ 命中 %s' % picked[0][:14]) if picked else '✘ 该源前3个分类全空'))
    if picked:
        cat_ok.append((src, tg.get('name'), picked[0], picked[1]))

# ---------- 5. /detail ----------
print('\n' + '-' * 78)
print('[detail] 逐源详情取歌')
detail_ok = []
for src, sname, tid, card in cat_ok:
    dd, ms = get('/detail?src=%s&ids=%s' % (urllib.parse.quote(str(src)), urllib.parse.quote(str(card.get('vod_id')))))
    v = (dd.get('list') or [{}])[0]
    songs = v.get('songs', [])
    print('    %-8s 详情歌曲 %d 首  %sms  例: %s' % (sname, len(songs), ms, (songs[0].get('name') if songs else '')[:20]))
    if songs:
        detail_ok.append((src, sname, songs))

# ---------- 6. /play 取链 + 真实拉音频 ----------
print('\n' + '-' * 78)
print('[play] 逐源取链 + 真实下载前 2KB 校验')
play_ok = []
for src, sname, songs in detail_ok:
    s = songs[0]
    p, ms = get('/play?src=%s&flag=%s&id=%s' % (
        urllib.parse.quote(str(src)), urllib.parse.quote(str(s.get('flag') or '')),
        urllib.parse.quote(str(s.get('id') or ''))), timeout=60)
    url = p.get('url') or ''
    hdr = p.get('header') or {}
    lrc = p.get('lyric') or ''
    status = '??'
    size = 0
    if url.startswith(('http://', 'https://')):
        try:
            req = urllib.request.Request(url, headers={'Range': 'bytes=0-2047', **hdr})
            with opener.open(req, timeout=30) as r:
                chunk = r.read(2048)
                status = str(r.status)
                size = len(chunk)
        except Exception as e:
            status = 'ERR:%s' % str(e)[:40]
    print('    %-8s %-16s url=%-5s dl=%-4s %6dB  lyric=%4d行  header=%s' % (
        sname, (s.get('name') or '')[:16], 'YES' if url else 'NO', status, size,
        len(lrc.splitlines()), list(hdr.keys()) or '-'))
    if url and size > 0:
        play_ok.append(sname)

print('\n' + '=' * 78)
print('汇总: 源=%d  分类可用=%d  详情可用=%d  取链+下载成功=%d' % (
    len(src_list), len(cat_ok), len(detail_ok), len(play_ok)))
print('可播源: %s' % ', '.join(play_ok))
print('=' * 78)
