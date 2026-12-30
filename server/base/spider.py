# -*- coding: utf-8 -*-
"""DrPY / TVBox Spider 基类的最小桩实现。

LX「TVBox音乐」网关只调用 py 源的标准生命周期方法（init / homeContent /
categoryContent / detailContent / searchContent / playerContent），
不提供 DrPY 框架的助手能力（self.fetch / self.post / self.getProxy 等）。
本目录 sources/ 下的源均为纯 requests 实现，直接兼容。

若以后要搬进来的 py 用到了 DrPY 助手方法，加载时会在服务日志里报错并跳过，
不会影响其他源。
"""


class Spider:
    def __init__(self, extend=""):
        self.extend = extend
        try:
            self.init(extend)
        except Exception:
            pass

    # ---- 生命周期 ----
    def init(self, extend=""):
        pass

    def getName(self):
        return ""

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    # ---- 内容 ----
    def homeContent(self, filter):
        return {}

    def homeVideoContent(self):
        return {}

    def categoryContent(self, tid, pg, filter, extend):
        return {}

    def detailContent(self, ids):
        return {"list": []}

    def searchContent(self, key, quick, pg=1):
        return {"list": []}

    def searchContentPage(self, key, quick, pg):
        return self.searchContent(key, quick, pg)

    # ---- 播放 ----
    def playerContent(self, flag, id, vipFlags):
        return {}

    def localProxy(self, param):
        return None
