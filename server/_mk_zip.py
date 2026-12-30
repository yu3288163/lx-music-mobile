#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""基于现有 xiaoai-server-clean.zip 重建 v3：只替换 app/server.py（其余原样保留）。"""
import os
import shutil
import zipfile

OLD = r"E:/用户目录/Desktop/xiaoai-server-clean.zip"
NEW = r"E:/用户目录/Desktop/xiaoai-server-clean-v3.zip"
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py")

data = open(SRC, "rb").read()
data = data.replace(b"\r\n", b"\n")            # Linux 容器里 \r 会导致 python 解析异常
if data.startswith(b"\xef\xbb\xbf"):
    data = data[3:]

tmp = NEW + ".tmp"
with zipfile.ZipFile(OLD) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
    for item in zin.infolist():
        if item.filename.endswith("app/server.py"):
            zout.writestr(item.filename, data)
            print("替换:", item.filename, len(data), "bytes")
        else:
            zout.writestr(item, zin.read(item.filename))
shutil.move(tmp, NEW)
print("生成:", NEW, os.path.getsize(NEW), "bytes")

with zipfile.ZipFile(NEW) as z:
    print("条目数:", len(z.namelist()))
    txt = z.read("app/server.py").decode("utf-8")
    for kw in ("/xiaoai/ranks", "/xiaoai/detail", "_XIAOAI_RANKS", "_aiting_kind"):
        print("  ", kw, "->", "OK" if kw in txt else "缺失!")
