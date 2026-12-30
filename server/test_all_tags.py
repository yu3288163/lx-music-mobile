#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TVBox 网关全分类测试：把每个源的每个分类都跑一遍
   分类 -> 卡片 -> 详情歌曲 -> 取链 -> 真实下载 2KB

用法：
  python test_all_tags.py                 # 测本机网关
  python test_all_tags.py http://飞牛IP:8899
  set LX_BASE=http://飞牛IP:8899 && python test_all_tags.py
"""
import json
import os
import sys
import time
import urllib.request
import urllib.parse
import urllib.error
from concurrent.futures import ThreadPoolExecutor

BASE = (os.environ.get('LX_BASE') or (sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8899')).rstrip('/')
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ONLY = os.environ.get('ONLY_SRC', '')          # 只测某个源名，如 ONLY_SRC=枫叶音乐
MAX_CAT = int(os.environ.get('MAX_CAT', '0'))  # 每个源最多测几个分类，0=全部
RESULTS = []


def get(path, timeout=45):
    t0 = time.time()
    try:
        with opener.open(BASE + path, timeout=timeout) as r:
            raw = r.read()
            try:
                return json.loads(raw.decode('utf-8', 'replace')), round((time.time() - t0) * 1000)
            except Exception:
                return {'_raw': raw[:200].decode('utf-8', 'replace')}, round((time.time() - t0) * 1000)
    except Exception as e:
        return {'_error': str(e)[:80]}, round((time.time() - t0) * 1000)


def try_download(url, header, timeout=25):
    """真实拉前 2KB，返回 (状态, 字节数, 错误)"""
    if not url.startswith(('http://', 'https://')):
        return 'NO_URL', 0, url[:40]
    try:
        req = urllib.request.Request(url, headers={'Range': 'bytes=0-2047', **(header or {})})
        with opener.open(req, timeout=timeout) as r:
            return str(r.status), len(r.read(2048)), ''
    except Exception as e:
        return 'ERR', 0, str(e)[:60]


def test_one(src, sname, tid, tname):
    """测一个分类：卡片 -> 详情 -> 取链 -> 下载"""
    c, ms = get('/category?src=%s&tid=%s&pg=1' % (urllib.parse.quote(str(src)), urllib.parse.quote(str(tid))), timeout=60)
    cards = c.get('list') or []
    if '_error' in c:
        return dict(src=sname, tag=tname, cards=0, songs=0, url='', dl='', note='接口错误:' + str(c['_error'])[:40], ms=ms)
    if not cards:
        return dict(src=sname, tag=tname, cards=0, songs=0, url='', dl='', note='分类空白', ms=ms)
    card = cards[0]
    dd, ms2 = get('/detail?src=%s&ids=%s' % (urllib.parse.quote(str(src)), urllib.parse.quote(str(card.get('vod_id') or ''))), timeout=60)
    v = (dd.get('list') or [{}])[0]
    songs = v.get('songs') or []
    if not songs:
        return dict(src=sname, tag=tname, cards=len(cards), songs=0, url='', dl='', note='详情无歌曲', ms=ms + ms2)
    s = songs[0]
    p, ms3 = get('/play?src=%s&flag=%s&id=%s' % (
        urllib.parse.quote(str(src)), urllib.parse.quote(str(s.get('flag') or '')),
        urllib.parse.quote(str(s.get('id') or ''))), timeout=60)
    url = p.get('url') or ''
    lrc = p.get('lyric') or ''
    st, sz, err = try_download(url, p.get('header') or {})
    note = ''
    if st == 'NO_URL':
        note = '未返回链接'
    elif st == 'ERR':
        note = err
    elif sz == 0:
        note = '下载为空'
    return dict(src=sname, tag=tname, cards=len(cards), songs=len(songs),
                url=url[:60], dl='%s/%dB' % (st, sz), lyric=len(lrc.splitlines()), note=note,
                song=(s.get('name') or '')[:20], ms=ms + ms2 + ms3)


def main():
    t, _ = get('/tags')
    tags = t.get('tags', [])
    print('网关: %s   源分组: %d' % (BASE, len(tags)))
    jobs = []
    for tg in tags:
        sname = tg.get('name') or ''
        if ONLY and ONLY not in sname:
            continue
        lst = tg.get('list') or []
        if MAX_CAT:
            lst = lst[:MAX_CAT]
        for cdef in lst:
            tid_full = str(cdef.get('id'))
            tid = tid_full.split('~', 1)[1] if '~' in tid_full else tid_full
            jobs.append((cdef.get('parent_id'), sname, tid, cdef.get('name')))
    print('待测分类总数: %d' % len(jobs))
    print('-' * 100)
    done = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        for r in ex.map(lambda j: test_one(*j), jobs):
            done += 1
            RESULTS.append(r)
            mark = 'OK ' if (r['dl'].startswith(('200', '206')) and r['cards'] and r['songs']) else 'BAD'
            print('[%s] %-6s %-14s 卡片%3d 歌%3d %-10s %-22s %s' % (
                mark, r['src'][:6], str(r['tag'])[:14], r['cards'], r['songs'],
                r['dl'], (r.get('song') or '')[:20], r['note']))
            if done % 10 == 0:
                print('  ... 进度 %d/%d' % (done, len(jobs)))
    # 汇总
    print('\n' + '=' * 100)
    print('按源汇总：')
    by_src = {}
    for r in RESULTS:
        by_src.setdefault(r['src'], []).append(r)
    for sname, rs in by_src.items():
        ok = [r for r in rs if r['dl'].startswith(('200', '206')) and r['songs']]
        empty = [r for r in rs if r['cards'] == 0]
        nosong = [r for r in rs if r['cards'] and not r['songs']]
        nolink = [r for r in rs if r['cards'] and r['songs'] and not r['dl'].startswith(('200', '206'))]
        print('  %-8s 共%3d 可用%3d  空白%2d 无歌曲%2d 取链失败%2d' % (
            sname[:8], len(rs), len(ok), len(empty), len(nosong), len(nolink)))
        if empty:
            print('           空白: %s' % ', '.join(str(r['tag'])[:10] for r in empty[:12]))
        if nosong:
            print('           无歌曲: %s' % ', '.join(str(r['tag'])[:10] for r in nosong[:12]))
        if nolink:
            print('           取链失败: %s' % ', '.join(str(r['tag'])[:10] for r in nolink[:12]))
    print('=' * 100)
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_all_tags_result.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(RESULTS, f, ensure_ascii=False, indent=1)
    print('明细已存: %s' % out)


if __name__ == '__main__':
    main()
