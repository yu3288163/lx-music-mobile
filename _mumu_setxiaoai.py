#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把模拟器里 App 的小爱服务器地址改成指定值（清空 → 输入 → 连接测试）。"""
import subprocess
import sys
import time

ADB = r"F:/Android/sdk/platform-tools/adb.exe"
DEV = "192.168.1.112:5555"
URL = sys.argv[1] if len(sys.argv) > 1 else "http://192.168.1.66:8899"


def sh(args):
    subprocess.run([ADB, "-s", DEV] + args, capture_output=True)


sh(["connect", DEV])
time.sleep(0.5)
# 1) 焦点落到 EditText
sh(["shell", "input", "tap", "772", "305"])
time.sleep(0.6)
# 2) 全选（Ctrl+A）+ 删除
sh(["shell", "input", "keyevent", "KEYCODE_MOVE_END"])
for _ in range(60):
    sh(["shell", "input", "keyevent", "67"])
time.sleep(0.4)
# 3) 输入新地址
sh(["shell", "input", "text", URL.replace(" ", "%s")])
time.sleep(0.8)
print("已输入:", URL)
