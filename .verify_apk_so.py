#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验 APK 内所有 .so 是否为合法 ELF（防止 libhermes.so 被覆盖成 Java 源码这类事故）。
用法: python3 .verify_apk_so.py <apk路径>
退出码: 0=全部完好, 1=有损坏
"""
import sys, zipfile, struct, os

def check_apk(path):
    z = zipfile.ZipFile(path)
    bad, ok = [], 0
    for n in z.namelist():
        if not n.endswith('.so'):
            continue
        d = z.read(n)[:20]
        if d[:4] != b'\x7fELF':
            bad.append((n, z.getinfo(n).file_size, d[:24]))
        else:
            ok += 1
    name = os.path.basename(path)
    status = 'OK' if not bad else 'BAD'
    print('[%s] %-52s so=%d 坏=%d' % (status, name, ok + len(bad), len(bad)))
    for n, sz, head in bad:
        print('      !!! %s size=%d head=%r' % (n, sz, head))
    return len(bad)

if __name__ == '__main__':
    total = 0
    for p in sys.argv[1:]:
        total += check_apk(p)
    print('---- 损坏 .so 总数:', total)
    sys.exit(1 if total else 0)
