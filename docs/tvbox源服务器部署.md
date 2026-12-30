# TVBox音乐源服务器部署说明（飞牛 NAS）

把 TVBox 的 py 音乐源放到飞牛 NAS 上跑，App **只填一个地址**，服务器上所有源都会出现在
搜索页 / 歌单页的源切换器里。以后 py 更新只换服务器文件，**App 不用动、不用重编译**。

---

## 一、原理

```
App「设置 → TVBox音乐源」填一个地址，如 http://192.168.1.66:8899
        │
        ▼
飞牛 NAS 上的网关（server/server.py，纯 Python 标准库 + py 源自己的依赖）
        │  动态加载 sources/*.py（DrPY 格式，原样使用，不需要翻译）
        ▼
各音乐站点
```

网关把 py 源的标准方法暴露成 HTTP 接口（与 TVBox 方法一一对应）：

| py 方法 | HTTP 接口 | App 里对应 |
|---|---|---|
| — | `GET /sources` | 启动时拿源列表 |
| `homeContent` | `GET /tags` | 歌单页分类标签（按源分组） |
| `categoryContent` | `GET /category?src&tid&pg` | 分类下的卡片 |
| `detailContent` | `GET /detail?src&ids` | 卡片里的歌曲（vod_play_url 拆条） |
| `searchContent` | `GET /search?key&pg&limit` | 搜索（**跨所有源聚合，按源轮转合并**） |
| `playerContent` | `GET /play?src&flag&id` | 取链（自动带上 py 返回的 Referer 等请求头） |

**架构原则：忠实直通（2026-10-25 起，最重要的一条）**

网关只是协议翻译器，不是数据加工厂。`sources/` 下的 py 与你在 TVBox 里跑的
`yy/` 原版一字不差（可 MD5 校验），网关把 DrPY 返回原样翻成 TVBox 信封：
分类/详情/搜索/取链全透传——**不过滤 VIP、不探死链、不换通道、不翻页凑数、
不另设封顶**。py 返回多少条，App 就显示多少条；py 在 TVBox 里空白/失败的，
App 同样空白/失败——这才是「与 TVBox 一致」。

> 10-24 及更早的版本里，适配器做过「智能增强」（多页凑数、死链探活、QQ 通道换
> 网易云、歌手卡片改造、自设 300 封顶），已全部撤销、恢复原版 py。旧版适配器
> 备份在 `.workbuddy/backups/server-sources-智能增强版-20261024.zip`。

---

## 二、部署到飞牛（Docker，推荐）

1. 把整个 `server/` 目录上传到 NAS，比如 `/vol1/1000/docker/lx-tvbox/`。
2. 把你的 py 源文件放进 `server/sources/`（就是桌面 `yy/` 里那些，`.py` 直接放，
   子目录不用）。**已内置 10 个：酷我/千千/影子/枫叶/聚合/爱听/DJ哟哟/DJ呦呦/汽水/酷狗。
   （酷我/千千/影子/枫叶/聚合/爱听/汽水/DJ哟哟/DJ呦呦 = 你的 yy/ 原版一字不差；
   酷狗是小爱服务器原版文件经适配器接入，你的 yy/ 里没有酷狗 py，见「二·补·三」。）**
3. SSH 进 NAS，执行：

```bash
cd /vol1/1000/docker/lx-tvbox
docker compose up -d --build
docker logs lx-tvbox          # 看到「已加载: xxx.py -> s0 (酷我音乐)」× N 即成功
```

4. 验证：浏览器打开 `http://NAS的IP:8899/health`，应返回 `{"ok":true,...}`。

> 端口想改：编辑 `docker-compose.yml` 里两处 `8899`（容器内外保持一致最省事）。

### 不想用 Docker（有 python3.9+ 就行）

```bash
cd server
pip install -r requirements.txt
./start.sh          # 或 bash start.sh
```

---

## 二·补、从原来的小爱服务器（xiaocai-server）迁移

你 NAS 上原来是「`main.py` + `base/` + 若干 py 散在根目录」的结构。迁到新网关不用重写任何
py，只是换个摆法：

| 原来的 | 现在的 | 动作 |
|---|---|---|
| `main.py`（旧服务器入口） | `server.py` | 用 `server.py` 替换（旧 main.py 留着无妨，新容器只跑 server.py） |
| 根目录下的 py 源文件 | `sources/` 文件夹 | 全部移进去，**平铺、不用注册、不用改代码** |
| `base/` | `base/` | 原样不动 |
| `__pycache__/` | — | 删掉，重启会自动重建 |

迁移后的目录：

```
app/
├── server.py          # 新入口（占原 main.py 的位置）
├── base/spider.py     # 不动
├── sources/           # ★ py 全在这里，平铺
│   ├── aitingyinyue.py
│   ├── kugou.py
│   └── kuwo.py
├── requirements.txt
├── Dockerfile
└── docker-compose.yml
```

注意事项：

- `main.py` **不要**放进 `sources/`——加载器只认带 `Spider` 类的文件，放进去会被跳过还刷日志。
- py 的文件名尽量沿用 `server/sources/` 里的原名（如 `[音]酷我音乐.py`）：显示名按文件名匹配，
  改名后个别源会退化成 `getName()` 的怪名字（酷我会显示成「小心儿悠悠」、枫叶显示成「首页」）。
- 你自己的 py 和内置的源可以混放，加载器全部加载；同源两个文件会出现两个入口
  （显示名自动加文件名后缀），建议一套用到底。

### 你的 kugou.py / kuwo.py 已接好（适配器方式）

这两个文件不是 DrPY Spider 格式，而是**纯函数模块**（对外暴露 search/artist_categories/
artist_songs/play），网关的加载器只认带 `Spider` 类的文件，直接放进去会被跳过。
已做适配接入，**原文件逻辑一行没动**，只修了两处接口变化：

| 文件 | 适配方式 | 修过的问题 |
|---|---|---|
| `kugou.py` | 新增 `酷狗音乐.py` 适配器（约 90 行，包着 kugou.py 的函数） | `_singer_songs`：接口改版后 `data` 直接是歌曲数组（旧代码当字典用会崩，导致歌手板块恒空） |
| `kuwo.py` | 新增 `酷我音乐.py` 适配器（含歌词：酷我 openapi，与内置版同接口） | 歌手/单曲接口主机 `www.kuwo.cn` → `wapi.kuwo.cn`（www 现在返回 "The request is illegal!"）；歌手数组键 `artistList` |

适配后的歌曲 id 是 base64url(JSON)，自带 name/singer——kuwo.play 的 VIP 跨源兜底
（酷我试听 → 自动换酷狗完整版）靠这两个字段搜同曲，所以必须带着走。
实测：酷我《晴天》酷我侧是 11 秒试听时自动换成酷狗完整版，歌词 63 行。

> 原 `[音]酷我音乐.py`（TVBox 原版，带 SSA 歌词）已改名 `_kuwo_builtin.py` 留在
> `sources/` 里——加载器跳过 `_` 前缀文件，想换回它只需改回原名。

---

## 二·补·二、增量迁入旧 xiaoai-server（Docker 容器接手 8899，推荐）

你 NAS 上是 Docker 跑旧小爱服务器（`xiaoai-music` 容器、`8899:8899`、`PORT=8899`、
镜像 CMD 是 `python main.py`、`app/` 挂载进容器）。迁到 TVBox 网关**端口哪儿都不动**——
让网关在同一个容器里接手 8899。用仓库根目录的增量部署包 **`nas-tvbox-addon.zip`**
（2026-10-24 晚第二版，17 个文件 = 10 源完整文件集），传到 NAS 解压到
`xiaoai-server/` 目录：

| 包内文件 | 放到 NAS 的 | 说明 |
|---|---|---|
| `requirements.txt` | `xiaoai-server/requirements.txt` | 覆盖：补 bs4/pycryptodome 等网关依赖（重建镜像时装） |
| `docker-compose.yml` | `xiaoai-server/docker-compose.yml` | 覆盖：**只加一行 `command: python /app/server.py`**，端口 8899 原样 |
| `app/server.py` | `xiaoai-server/app/server.py` | 网关本体（新增，与 main.py 平级） |
| `app/base/spider.py` | `xiaoai-server/app/base/spider.py` | 覆盖成实测版（是旧版功能的超集，安全） |
| `app/sources/` 下 12 个 py | `xiaoai-server/app/sources/` 同名 | 覆盖/新增：10 个源 + kugou/kuwo 两个被适配器引用的函数模块（NAS 上缺的一并补齐，凑齐 10 源） |

`app/sources/` 里其余 py 和 `main.py` 都不用动。然后：

```bash
cd 你的/xiaoai-server
docker compose up -d --build     # 老版本 docker 用 docker-compose
docker logs xiaoai-music         # 看到「共 10 个源」即成功
```

- **端口全程 8899**：compose 的 `ports`、`PORT` 环境变量、App 里填的地址，哪儿都不用改
  （server.py 读 `LX_PORT`/`PORT`，默认都是 8899）。
- `command:` 只是覆盖镜像的 CMD——Dockerfile 不用改、main.py 不用改名；删掉 compose 里
  这行再 `up -d` 就回到旧小爱服务器。
- `--build` 只是因为依赖变了要装进镜像；**以后换 py 源只需 `docker compose restart`**
  （或 `curl -X POST http://NASIP:8899/reload`），不用再重建。
- 若构建时 pip 超时：Dockerfile 第 10 行 `pip install` 后加
  `-i https://pypi.tuna.tsinghua.edu.cn/simple`。

**「入库」的变化**（新旧最大的区别）：

| | 旧 main.py | 新 server.py |
|---|---|---|
| 加一个源 | 改代码：`from xxx import ...` 手工导入 + 写路由 | 文件丢进 `sources/`，`/reload` 即生效 |
| 源列表 | 写死在代码里（就 3 个） | 启动自动扫描，带 `Spider` 类的自动加载，按文件名排序发 key `s0`~`sN` |
| 显示名 | 代码里配 | 按文件名匹配（`DISPLAY_OVERRIDES`），没配到才用 `getName()` |
| 不想加载某文件 | 删代码 | 文件名加 `_` 前缀（如 `_kuwo_builtin.py`） |

旧那 3 个源在新网关里的形态：爱听 = 原样直接加载（Spider 格式）；酷狗/酷我 = 函数模块，
由 `sources/酷狗音乐.py`、`酷我音乐.py` 两个适配器包装（原文件一行不动）。
本方案已按 NAS 实际目录结构（`app/server.py` + `app/base` + `app/sources`）模拟实测通过：
10 源全部加载，`/health`、`/sources`、`/reload` 正常。

### 本次修复内容（2026-10-24 全源实测后，第二版增量包）

增量包里的 py 是修好的版本，覆盖同名文件即可。**第一轮修复**（上一版部署包含，仍有效）：

| 文件 | 修复内容 |
|---|---|
| `app/server.py` | `playerContent` 返回非 http(s) 协议的一律当空，让兜底逻辑接管 |
| `[音]影子音乐.py` | 取链失败走兜底时歌词不再丢（此前播放栏显示「歌词获取失败」） |
| `[音]千千音乐.py` | 取链失败不再把 `so:` 开头的原始 id 当链接返回（播放器报 unknown url type） |
| `汽水音乐.py` | 上游 `/discover` 接口结构变了：旧 `entity.feed_scene_mode` 已下线，改为 `resources[].type` + `style.title`；歌单详情改读 `media_resources`（`playlist.medias` 是空的）；榜单分类用内置固定榜单 id 补上。**修前歌单页三个分类全空白** |
| `[音]枫叶音乐.py` | `detailContent` 现在会把歌单展开成歌曲列表（原来把歌单 id 直接当播放地址，点歌必然失败） |
| `kuwo.py` | `wapi.kuwo.cn` 改走 https（纯 http 会被环境里的 http_proxy 拦成 403） |

**第二轮修复（2026-10-24 晚，针对「很多分类不出来 / 点卡片只有 1 首歌」）**：

| 文件 | 修复内容 |
|---|---|
| `[音]千千音乐.py` | 「英文歌曲」空白：上游对该关键词前两页几乎全是 VIP 歌，单页过滤后剩 0 条。现在不足一页自动翻上游页凑够 20 首免费歌（最多 4 页、TSID 去重、翻页游标保证不重不漏）。经典金曲 19→54 首、电子音乐 6→30 首同步受益 |
| `[音]音乐聚合.py` | 「QQ音乐」空白：iqwq.cn 的 qq 通道不再返回播放 url（站点自身也解析不出），换成实测 40/40 关键词有结果且返回 audio/mpeg 直链的**网易云通道**；一听保留。新增直链探活（Content-Type 非 audio 即弃），滤掉网易云约 1/4 的 404 错误页死链 |
| `[音]影子音乐.py` | 「点卡片只有 1 首歌」：分类页改为**榜单卡片**（热歌榜/飙升榜/新歌榜/原创榜，封面并行取），详情返回整榜歌曲（网易云热歌榜 200 首、酷狗榜 30 首） |
| `酷我音乐.py` / `酷狗音乐.py` | 「点卡片只有 1 首歌」：分类页改为**歌手卡片**（每分类 30 位），详情返回该歌手 50 首热门单曲；搜索行为不变 |
| `[音]爱听音乐.py` | 「TOP榜单/新歌榜只有 1 首歌」：改为整榜一张卡片，详情解析榜单页全部歌曲（TOP 榜 164 首、新歌榜 100 首）；「高清MV」摘除（上游 vplay 接口各清晰度均返空，功能维护中） |

**实测结论（本机 10 源 × 139 分类全量回归，2026-10-24 晚，分类→卡片→详情→取链→真实下载 2KB）**：

- 全过 9/10 源（空白 0、无歌曲 0）：DJ呦呦(11 分类)、DJ哟哟(11)、千千音乐(12)、
  影子音乐(2)、爱听音乐(6)、音乐聚合(2)、汽水音乐(3)、酷我音乐(10)、酷狗音乐(12)
- 枫叶音乐(70)：上游站点 `fy-musicbox-api.mu-jie.cc` 当时整体故障（取链接口超时/返空，
  31 个分类间歇空白），与本包代码无关——今早同代码实测 70/70 全过，站点恢复即用
- 「只有 1 首歌」的源（影子/酷我/酷狗/爱听榜单）改造后详情分别出 200/50/50/164 首

**第三轮修复（2026-10-24 深夜，酷我/酷狗歌手歌曲补全到 300 首 + App 端歌词稳定性）**：

用户对比发现「TVBox 里林俊杰 300 首，App 的酷我只有 30 首」。根因是三层实现的歌手歌曲
翻页策略没对齐原始 py（`yy/[音]酷我.py` 的 `_get_artist_songs` 是**翻 10 页 ×30、封顶 300 首**，
TVBox 应用跑的就是这份 py）。**本轮没有改任何原始 py**，只改实现：

| 文件 | 位置 | 修复内容 |
|---|---|---|
| `酷我音乐.py` | NAS（本包） | 歌手卡片详情改为翻页取全量：10 页 ×30、封顶 300 首、空页即止，与 py 算法一致；`vod_remarks` 补「歌曲 : N首」。实测林俊杰 300 首（第 30 首仍是「裹着心的光」，顺序未变） |
| `酷狗音乐.py` | NAS（本包） | 同上（酷狗歌手接口支持翻页）。实测周杰伦 300 首 |
| `py/sources/kuwo.js` | App（需重装 APK） | ① 歌手歌曲同样翻页补全到 300 首；② `getList`/`getListDetail` 的 `total` 改真实值（歌手 1837、歌曲实际数）——此前 total 写成当页长度 30，App 按 `ceil(total/limit)` 判定「到底」，列表死在 30；③ 歌词接口从约 50% 概率返「音乐查询失败」的 `m.kuwo.cn/newh5/...` 换成 py 同款的 `kuwo.cn/openapi/v1/www/lyric/getlyric`（实测 22/22 稳定），解决「歌词获取失败」 |
| `src/utils/musicSdk/tvbox/index.js` | App（需重装 APK） | 网关返回 `{"error":...}` 时直接抛出，歌单页不再静默显示空白（会显示错误原因 + 可重试） |

> App 端两处改动**需要重装 APK 才生效**；NAS 侧两个适配器覆盖后 `docker compose restart`（或 `/reload`）即可。
>
> 若 App 歌单页的 TVBox 标签页出现空白并显示「源不存在: sX」：是 App 内存里缓存的旧标签 id
> 在 NAS 换过 py 文件后对不上源了——**强制停止 App 再打开**（标签缓存是会话级的）即可。

---

## 二·补·三、第四轮：忠实直通整改（2026-10-25，恢复原版 py）

**起因**：用户对比 TVBox 与 App 发现处处不一致（300 首 vs 30 首、卡片结构不同、
能听的歌不同），追问「你就只管让 App 可执行 py 像 TVBox 不行？py 返回多少数据
就应该显示多少数据」。核查确认：TVBox 应用跑的是 `yy/` 原版 py，而网关侧
① 5 个源用的是我加过「智能增强」的副本；② 酷我/酷狗根本没跑用户的 py，
而是包了小爱旧模块 `kuwo.py`/`kugou.py` 自己实现了一套。**用户的 py 一个字节
都没有被改过**，但不一致的责任在网关侧的加工。

**整改（本包即整改后状态）**：

| 动作 | 文件 |
|---|---|
| 恢复原版 | `app/sources/[音]千千音乐.py`、`[音]影子音乐.py`、`[音]枫叶音乐.py`、`[音]爱听音乐.py`、`[音]音乐聚合.py` —— 与 `yy/` 逐字节一致 |
| 改直跑 | `app/sources/[音]酷我.py` —— 你的原版 py 直接进网关跑，删掉我的「酷我音乐.py」适配器 |
| 保留待定 | `app/sources/酷狗音乐.py` —— 你的 `yy/` 里没有酷狗 py，这个是小爱旧模块适配器；要删要留你定 |

**一致性实测（网关 HTTP 输出 vs 原版 py 直跑输出逐项对比）**：

- 酷我分类：30 位歌手，顺序、pagecount=9999、limit=90、total=999999 全一致
- 酷我歌手详情：300 首，**歌名顺序完全一致**（前 3/后 3 逐字相同）， remarks 一致
- 酷我取链：header 一致、歌词一致（py 自带 openapi 歌词，经 subs 提取）
- 千千分类：11 首、名字/页码/总数全一致

**全量回归（141 分类，分类→卡片→详情→取链→真实下载 2KB）**：

- 全过：酷我 10/10（歌 300 = py 自己的封顶）、酷狗 12/12、爱听 7/3+4、影子 3/3、
  汽水 3/3、音乐聚合 2/2（QQ+一听原版通道）、DJ呦呦/哟哟 各 11/11
- 千千 11/12：「英文歌曲」空白 = **原版 py 单页过滤 VIP 后剩 0 的固有行为**
  （TVBox 里同样空白）。要凑数得改 py——你说了算，网关不擅自加
- 枫叶 70 个分类取链失败：上游站点 `fy-musicbox-api.mu-jie.cc` 当时整体故障，
  与代码无关（TVBox 直跑同样失败）

**上传（已部署过的，只做两件事）**：

1. 覆盖 `app/sources/` 下全部 py（本包即最新全集）→ `docker compose restart`
2. 删掉 NAS 上旧的 `app/sources/酷我音乐.py`（已被 `[音]酷我.py` 取代，
   不删会多出一个「酷我音乐」源）
3. 把 `yy/汽水音乐.py`（你 10-23 更新过的 29KB 新版）拷进 `app/sources/`
   ——NAS 上现在还是旧版（14KB），不换则汽水与 TVBox 不一致

> 源 key（s0~s9）按文件名加载序重排，App 需强制停止再打开一次刷新源列表。

---

## 三、App 里配置（只此一处）

1. 打开 App → 设置 → **TVBox音乐源** → 服务器地址填 `http://NAS的IP:8899`
   ★ **只填到端口**：不要把 `/sources` 这类接口路径填进来——App 会自己拼，
   填了反而连不上（新版 App 已做容错会自动修掉，手里的旧版不会）。
2. 点**连接测试**：显示「连接成功 + 源列表 + 搜索 N 条」即通。
3. 去搜索页 / 歌单页，右上角源切换器里选 **TVBox音乐**：
   - 搜索：一次搜服务器上所有源，结果按源轮转混合（每页各源都有，不会前几个源占满）；
   - 歌单页：标签就是各源的 TVBox 分类（按源分组显示），点进去是卡片 → 歌曲；
   - 点歌即播，取链时自动带上 py 要求的 Referer（酷我/DJ 这类防盗链源不用手动配）；
   - **搜索结果里的卡片条目**（酷我返的歌手卡等，无播放地址）：与 TVBox 一致——
     点击先取详情，多首（歌手 300 首）跳歌单列表页，单首直接播放
     （需 2026-10-25 之后的 App + 开了 `card` 标记的服务器，旧版 App 点它会播放失败）。

### App 端自测脚本

改完 py 源后，在服务器所在机器上跑一遍全链路自测（会真实下载 2KB 音频验证能不能播）：

```bash
python server/test_gateway.py 晴天        # 关键字可改，默认「晴天」
```

输出会逐源列出：分类卡片数、详情歌曲数、取链 URL、下载状态码与字节数、歌词行数，
最后给「分类可用 N/10、详情可用 N/10、取链+下载成功 N/10」的汇总。
改 py 源后先跑它，再打包/部署，能省掉反复在手机上试。

还有一个**全分类回归脚本** `server/test_all_tags.py`：把每个源的每个分类都跑一遍
（分类→卡片→详情→取链→真实下载 2KB），按源汇总空白/无歌曲/取链失败数，
明细存 `server/_all_tags_result.json`。改了分类/详情相关代码后跑它最稳妥：

```bash
python server/test_all_tags.py                      # 测本机网关
python server/test_all_tags.py http://NAS的IP:8899   # 测 NAS 上的网关
ONLY_SRC=酷我音乐 python server/test_all_tags.py     # 只测某个源
```

**这个脚本不用传到飞牛，在你电脑上跑就行**（只要电脑能访问到网关）：
脚本默认测 `http://127.0.0.1:8899`，要测 NAS 上的网关，把地址作为第 2 个参数传进去：

```bash
# 测 NAS 上的网关（换成你飞牛的真实 IP 或域名）
python server/test_gateway.py 晴天 http://192.168.1.5:8899

# 或者用环境变量（Windows）
set LX_BASE=http://192.168.1.5:8899 && python server/test_gateway.py 晴天
```

只用 Python 标准库，不需要装任何依赖；自动绕过系统代理（代理会干扰内网访问）。
如果想在 NAS 容器里跑也可以：把 `test_gateway.py` 拷到 `app/` 目录后
`docker compose exec lx-tvbox python /app/test_gateway.py 晴天`，
但意义不大——在电脑上测的是同一条 HTTP 链路，还更方便看输出。

---

## 四、以后 py 源怎么更新（重点）

| 场景 | 操作 | App 要不要动 |
|---|---|---|
| 某个 py 失效，网上有新版 | 用新文件替换 `sources/` 里的旧文件，然后 `curl -X POST http://NASIP:8899/reload` | 不动 |
| 增加新 py | 文件丢进 `sources/`，`/reload` | 不动 |
| 删一个源 | 删文件，`/reload` | 不动 |
| 连 reload 都懒得敲 | 重启容器：`docker restart lx-tvbox` | 不动 |

`/reload` 也可以在浏览器直接访问（GET/POST 都行），服务日志会打印每个源的加载结果，
加载失败的文件会跳过并说明原因，不影响其他源。

---

## 五、鉴权与网络

- **默认不鉴权**（内网自用）。要开：`docker-compose.yml` 里取消 `LX_TOKEN` 注释并填一个
  足够长的随机串；App 侧目前不发送 token，**开鉴权前先跟我说，我给 App 补上输入框**。
- 手机必须和 NAS 同一内网（同一路由器/Wi-Fi）。用 5G/流量连不上内网 IP；
  想外网用，需要域名 + 反代 + HTTPS，并务必开 token。
- 服务只监听你给的端口，没有其他出网行为；请求全部由 py 源自行发起。

---

## 六、排障

| 现象 | 原因 / 处理 |
|---|---|
| 连接测试「无法连接」 | 手机与 NAS 不同网段；网关没起（`docker logs xiaoai-music` 看有没有报错）；端口不一致 |
| 地址里带了 `/sources` 连不上 | 接口路径当地址填了：只填 `http://IP:端口`（App 会自己拼 `/sources`） |
| 容器起来又退出 / 报 `Address already in use` | 8899 被别的容器占了：`docker ps` 查；本方案网关就在同一容器里跑，不存在抢端口 |
| 源列表为空 | `sources/` 里没有 .py，或全部加载失败——看 `docker logs xiaoai-music` |
| 容器日志缺某个源 | 该文件加载失败被跳过（日志有原因）；不影响其他源 |
| 某个源搜不出歌 | 源站接口变了：浏览器/curl 直接打该站验证；是源站问题就等新版 py |
| 能播但没歌词 | 该 py 的 `playerContent` 没返回歌词（酷我/DJ/聚合已支持自动提取） |
| 点歌提示「换源失败」 | 该首在源站是 VIP/无版权，py 返回空地址；换一首即可 |
| 爱听源首次搜索慢 | 它要过人机验证（自动绕过，约 3~8 秒），聚合搜索会等最慢的源，属正常 |
| 日志刷 `InsecureRequestWarning` | 部分 py 用 http 接口，警告无害；想安静可加 `PYTHONWARNINGS=ignore` |
| 手机/模拟器连**电脑上的网关**超时，但电脑自己开 `/health` 正常 | **Windows 防火墙拦了 8899 入站**（同机访问走回环不过滤，跨设备被静默丢弃）。管理员 PowerShell 放行：`New-NetFirewallRule -DisplayName "LX TVBox 8899" -Direction Inbound -LocalPort 8899 -Protocol TCP -Action Allow`。连 NAS 不存在此问题 |
| 飞牛 NAS 手机连不上、电脑浏览器能开 | 飞牛「设置 → 防火墙」放行 8899（Docker 端口映射默认放行，开过防火墙才会拦） |
| 歌单页切到 TVBox音乐 显示「到底啦~」空白 | 旧版 App 的 bug：未选分类时直接返空。已修（自动取第一个源的第一个分类兜底），用新版 APK |
| 某个源的分类页整页空白 | 先区分：**TVBox 直跑同一个 py 也空白** = py 的固有行为（如千千「英文歌曲」单页过滤 VIP 后剩 0），网关不擅自加数据，要补得改 py；只有 TVBox 有数据而 App 空白才是网关/App 问题，看 `docker logs` 有没有该源的加载失败或异常 |
| 点卡片进去只有 1 首歌 / 歌曲数与 TVBox 不一致 | 2026-10-25 起网关跑的是 yy/ 原版 py，App 与 TVBox 逐字一致；若仍不一致，检查 NAS 上 `sources/` 的 py 是否被旧版适配器顶掉（酷我应是 `[音]酷我.py`，不是 `酷我音乐.py`），或 App 缓存了旧标签（强制停止 App 再开） |
| 歌单能打开但点歌报「unknown url type」 | 该 py 的 `playerContent` 返回的不是 http(s) 链接（如 `so:12345`）。网关侧已过滤，源侧也要改 |
| 歌单卡片点进去没有歌曲 | 该 py 的 `detailContent` 没展开歌单（把歌单 id 直接当播放地址）。TVBox 语义下 detail 必须返回歌曲列表 |
| 某个源分类 403 / 整页空白但日志无异常 | 网关进程环境里有代理变量（`HTTP_PROXY`/`HTTPS_PROXY`），py 的请求被路由到不通的代理，异常被 py 自己吞掉。NAS  Docker 里没有这些变量、无此问题；若在电脑上直跑 server.py，先 `unset HTTP_PROXY HTTPS_PROXY` 再启动 |

---

## 七、与 App 内置源的关系（两阶段）

- **第一阶段（现在）**：App 里原有的 9 个内置 js 源（酷我/千千/影子/枫叶/聚合/爱听/
  DJ哟哟/DJ呦呦/汽水）**保留**——不依赖 NAS，离线可播；TVBox音乐是新增的第 10 类源。
- **第二阶段（服务器稳定跑一段时间后）**：把那 9 个 js 源从 App 里下线，统一走服务器，
  App 更干净、不再需要「翻译」维护。届时跟我说，我来删（改动集中在
  `src/utils/musicSdk/py/` 与 5 处注册点，半小时的事）。

---

## 八、目录结构

```
server/
├── server.py            # 网关本体（纯标准库，零框架依赖）
├── base/spider.py       # DrPY Spider 基类桩（py 只用到空基类）
├── sources/             # ★ py 源放这里（用户维护；2026-10-25 起 = yy/ 原版一字不差）
│   ├── [音]DJ呦呦.py     # 你的 TVBox 原版
│   ├── [音]DJ哟哟.py     # 你的 TVBox 原版
│   ├── [音]千千音乐.py   # 你的 TVBox 原版（已还原，勿再加"增强"）
│   ├── [音]影子音乐.py   # 你的 TVBox 原版
│   ├── [音]枫叶音乐.py   # 你的 TVBox 原版
│   ├── [音]爱听音乐.py   # 你的 TVBox 原版
│   ├── [音]酷我.py       # 你的 TVBox 原版（直跑，替代旧适配器）
│   ├── [音]音乐聚合.py   # 你的 TVBox 原版
│   ├── 汽水音乐.py       # 你的 TVBox 原版（NAS 上是旧版，待换 29KB 新版）
│   ├── 酷狗音乐.py       # 适配器（包 kugou.py）——你的 yy/ 里没有酷狗，去留待定
│   ├── kuwo.py           # 小爱旧函数模块（已无人引用，保留只为兼容）
│   ├── kugou.py          # 小爱旧函数模块（被酷狗适配器引用）
│   └── _kuwo_builtin.py  # 早期测试副本（_ 前缀，加载器跳过）
├── requirements.txt     # py 源依赖：requests/bs4/pyquery==2.0.0/cssselect==1.2.0/lxml/pycryptodome
├── Dockerfile
├── docker-compose.yml
├── start.sh             # 不用 Docker 时用：venv+镜像回退+pyquery/cssselect 自检
└── stop.sh
```

App 侧对应文件：`src/utils/musicSdk/tvbox/`（协议客户端，约 200 行），
设置页 `设置 → TVBox音乐源`。新增 py 源时这两个文件都不用改。
