#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MuMu 模拟器 UI 自动化小工具（adb 封装）：dump / tap / text / shot。

用法：
  python _mumu_ui.py dump                 打印所有可见节点（text + bounds）
  python _mumu_ui.py tap <x> <y>          点击
  python _mumu_ui.py taptext <文本>        按文本点击（首个匹配）
  python _mumu_ui.py text <字符串>         输入文本（ASCII 用 input text，中文用广播方式不可行，故尽量用 taptext）
  python _mumu_ui.py shot <文件名>         截图到 _shots/
  python _mumu_ui.py key <KEYCODE>        按键（4=返回, 66=回车）
"""
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ADB = r"F:/Android/sdk/platform-tools/adb.exe"
DEV = "192.168.1.112:5555"
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_shots")


def sh(args, quiet=False):
    p = subprocess.run([ADB, "-s", DEV] + args, capture_output=True)
    out = p.stdout.decode("utf-8", "replace")
    if not quiet and p.returncode:
        print("[adb err]", args[:3], p.stderr.decode("utf-8", "replace").strip()[:200])
    return out


def nodes():
    sh(["shell", "uiautomator", "dump", "/sdcard/_ui.xml"], quiet=True)
    raw = sh(["shell", "cat", "/sdcard/_ui.xml"], quiet=True)
    if "<" not in raw:
        return []
    try:
        root = ET.fromstring(raw)
    except Exception:
        return []
    out = []
    for n in root.iter("node"):
        b = n.get("bounds") or ""
        nums = [int(x) for x in b.replace("[", " ").replace("]", " ").replace(",", " ").split() if x.isdigit()]
        if len(nums) != 4:
            continue
        out.append({
            "text": n.get("text") or "",
            "desc": n.get("content-desc") or "",
            "cls": (n.get("class") or "").split(".")[-1],
            "bounds": nums,
            "clickable": n.get("clickable") == "true",
        })
    return out


def center(nd):
    x1, y1, x2, y2 = nd["bounds"]
    return (x1 + x2) // 2, (y1 + y2) // 2


def cmd_dump(_=None):
    for n in nodes():
        label = n["text"] or n["desc"] or "(no text)"
        print("%-28s %-16s %-24s click=%s" % (label[:28], n["cls"][:16], n["bounds"], n["clickable"]))


def cmd_tap(a):
    sh(["shell", "input", "tap", a[0], a[1]])
    print("tap", a[0], a[1])


def cmd_taptext(a):
    key = a[0]
    for n in nodes():
        if key in (n["text"] or "") or key in (n["desc"] or ""):
            x, y = center(n)
            sh(["shell", "input", "tap", str(x), str(y)])
            print("taptext %r -> (%d,%d)" % (key, x, y))
            return
    print("未找到文本:", key)


def cmd_text(a):
    s = a[0].replace(" ", "%s")
    sh(["shell", "input", "text", s])
    print("input:", a[0])


def cmd_shot(a):
    os.makedirs(SHOTS, exist_ok=True)
    path = os.path.join(SHOTS, a[0])
    with open(path, "wb") as f:
        p = subprocess.run([ADB, "-s", DEV, "exec-out", "screencap", "-p"], capture_output=True)
        f.write(p.stdout)
    print("shot ->", path, os.path.getsize(path), "bytes")


def cmd_key(a):
    sh(["shell", "input", "keyevent", a[0]])
    print("key", a[0])


if __name__ == "__main__":
    sh(["connect", DEV], quiet=True)
    time.sleep(0.5)
    # 每次运行都重建反向端口映射：把模拟器 127.0.0.1:9999 转发到主机网关 8899
    # （adb daemon 会随会话结束被回收，映射随之失效，故每条命令内都要重做）
    sh(["reverse", "tcp:9999", "tcp:8899"], quiet=True)
    fn = {"dump": cmd_dump, "tap": cmd_tap, "taptext": cmd_taptext,
          "text": cmd_text, "shot": cmd_shot, "key": cmd_key}.get(sys.argv[1])
    if not fn:
        print(__doc__)
    else:
        fn(sys.argv[2:])
