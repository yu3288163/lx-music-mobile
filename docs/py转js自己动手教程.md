# 自己动手：把 TVBox 的 py 源翻成 LX 的 js

> 适用场景：某个 py 源失效了 / 你桌面 `yy/` 里又多了新 py，想自己加进 App。
> 本文所有代码都来自本项目里**已经跑通的源**（酷我、汽水等），不是纸上谈兵。

---

## 一、先回答你的三个问题

### Q1：每个 py 单独转成一个 js，还是多个 py 合并成一个 js？

**一个 py = 一个 js，不能合并。**

原因：App 里「源」是最小单位。切源菜单、搜索页右上角、歌单页右上角，都是按「源」列的。
一个 js 模块只注册一个源 id，App 就只显示一个源。你把 5 个 py 写进一个 js，
App 只会显示其中一个，其余 4 个根本不出现在界面上。

正确结构（本项目实际目录）：

```
src/utils/musicSdk/py/
├── util.js            ← 公共工具，所有源共用（只维护这一份）
├── playHeaders.js     ← Referer 暂存，所有源共用
├── index.js           ← 花名册：每个源登记一行
└── sources/
    ├── kuwo.js        ← [音]酷我.py
    ├── qianqian.js    ← [音]千千音乐.py
    ├── qishui.js      ← 汽水音乐.py
    └── 你的源.js       ← 你的新 py
```

### Q2：我自己能转化吗？

**能，90% 是机械替换。**

一个 py 源翻成 js，工作量分布大致是：

| 部分 | 占比 | 难度 |
|---|---|---|
| 语法替换（requests→httpGet、f-string→模板字符串、for→for...of） | ~60% | 查对照表，零思考 |
| 字段搬运（item.get('NAME') → item.NAME） | ~25% | 零思考 |
| 源独有的签名/取链逻辑 | ~10% | 照抄你 py 里现成的代码 |
| 适配 LX 的返回格式（songmid 前缀、{ promise } 包装） | ~5% | 有固定模板 |

真正难的从来不是「翻译」，而是**这个源网站的接口什么时候变了、参数怎么签名**——
而这些逻辑你的 py 里本来就有，照搬即可。

### Q3：py 失效了，不想重新编译 App，能不能只换 js？

**新源做不到，必须重打包。** 说清楚原因：

App 设置里那个「在线导入：填一个 http(s):// 链接」，导入的是 **js 脚本**，不是 py。
而且就算你把 py 翻成 js 填进去也没用——自定义源沙箱（QuickJS）的白名单只开放了
`kw / kg / tx / wy / mg / local` 六个**已有源**的 `musicUrl / lyric / pic` 动作，
**没有搜索、没有歌单能力**。py 源是「新源」，需要搜索，所以导不进去。

这就是你截图里那个对话框填了也白填的原因。

所以现实路径是：

```
py 变了 → 改 js → 重打包 APK（一条命令，约 2 分钟）→ 覆盖安装
```

重打包命令见第八节，真的很简单。**如果你希望「以后源再变也永不编译 App」**，
唯一的路是把源逻辑挪到服务器上（远程源方案），见第九节——你有一台飞牛 NAS，具备条件。

---

## 二、心智模型：py 的「影视结构」→ LX 的「音乐结构」

TVBox 的 py 是按「影视点播」设计的，LX 是按「音乐播放器」设计的，两边概念要换脑子：

| py（DrPY Spider） | LX 音乐源（js 模块导出） |
|---|---|
| `searchContent(key, pg)` 返回 vod 列表 | `musicSearch.search(str, page, limit)` 返回歌曲列表 |
| `homeContent` 返回分类 | `songList.getTags()` 返回分类标签 |
| `categoryContent(tid, pg)` 返回某分类的视频 | `songList.getList(sortId, tagId, page)` 返回歌单卡片 |
| `detailContent` 里 `vod_play_url`（`名字$id#名字$id`）拆条 | `songList.getListDetail(listId, page)` 返回歌曲列表 |
| `playerContent` 取播放地址 | `getMusicUrl(songInfo, type)` |
| `playerContent` 里的 lrc | `getLyric(songInfo)` |
| `vod_pic` 封面 | `getPic(songInfo)` |
| `init(extend)` | `init()` |

一个 js 模块的完整契约（照这个结构写就不会错）：

```js
export default {
  name,                    // 源显示名
  musicSearch: {           // 搜索页用
    limit: 30,
    async search(str, page = 1, limit = 30) {
      // 返回 { list: [歌曲...], total, allPage, limit, source: id }
    },
  },
  songList: {              // 歌单页用
    sortList: [{ name: '默认', tid: 'recommend', id: 'default' }],
    async getTags() { /* 返回 { tags, hotTag, source } */ },
    async getList(sortId, tagId, page) { /* 返回歌单卡片 list */ },
    async getListDetail(listId, page) { /* 返回歌曲 list */ },
  },
  leaderboard: {           // 可选，排行榜页用
    async getBoards() { /* 返回 { list: [{id, name}] } */ },
    async getList(bangid, page) { /* 返回歌曲 list */ },
  },
  getMusicUrl(songInfo, type) {   // 注意：返回 { promise }，不是 Promise
    return { promise: (async () => ({ url, type }))() }
  },
  getLyric(songInfo) {           // 同样返回 { promise }
    return { promise: (async () => ({ lyric, tlyric: '', rlyric: '', lxlyric: '' }))() }
  },
  getPic(songInfo) { return Promise.resolve(songInfo.img || '') },
  init() { return Promise.resolve() },
}
```

**最容易错的一点**：每首歌的 id（songmid）必须带上前缀 `${源id}~`，例如 `pykuwo~12345`。
App 的播放链路靠这个前缀决定「这首歌归哪个源、调哪个模块的 getMusicUrl」。
`getMusicUrl` 里再 `songmid.slice(songmid.indexOf('~') + 1)` 切回来。

---

## 三、语法对照表（90% 的工作量在这里）

| Python | JavaScript | 备注 |
|---|---|---|
| `requests.get(url, headers=h, timeout=10)` | `httpGet(url, h)` | 来自 `../util` |
| `requests.post(url, data={...})` | `httpPostForm(url, {...}, h)` | 表单 |
| `requests.post(url, json={...})` | `httpPostJson(url, {...}, h)` | JSON body |
| `r.json()` | httpGet/httpPost 直接返回解析好的对象 | 自动处理 gzip、自动 JSON |
| `r.text` | `httpGet(url, h, undefined, { binary: true })` 再 `toString('utf8')` | 页面超过 ~95KB 时 `r.text` 会截断（DJ 源踩过） |
| `r.content` | 同上，`binary: true` | |
| `hashlib.md5(s.encode()).hexdigest()` | `md5(s)` | **别用框架的 toMD5**，中文会算错 |
| `base64.b64encode/b64decode` | `b64encode / b64decode` | |
| `base64.urlsafe_b64encode(s).rstrip(b'=')` | `b64urlEncode(s)` | |
| `time.time()` | `Date.now()` | |
| `quote(s)` | `encodeURIComponent(s)` | |
| `re.findall(r'x(y)z', s)` | `matchAll(/x(y)z/g, s)` | |
| `re.search(...).group(1)` | `matchOne(/.../, s)` | 取不到返回空串 |
| `d.get('k', {})` | `(d \|\| {}).k` 或 `d?.k ?? {}` | |
| `d['a']['b']` | `d?.a?.b` | |
| `f"{a}/{b}"` | 模板字符串 `` `${a}/${b}` `` | |
| `for x in arr:` | `for (const x of arr) {}` | |
| `[f"...{x}" for x in arr]` | `arr.map(x => `...`)` | |
| `x if c else y` | `c ? x : y` | |
| `try/except Exception as e:` | `try {} catch (e) {}` | |
| `str(x)` | `String(x)` | |
| `int(x) or 0` | `parseInt(x) \|\| 0` | |
| `s.strip()` | `s.trim()` | |
| `s.replace('a','b')` | `s.replace(/a/g,'b')` | ⚠️ JS 默认只替换第一个，必须加 `/g` |
| `'#'.join(list)` | `list.join('#')` | |
| `list[:300]` | `list.slice(0, 300)` | |
| `len(x)` | `x.length` | |
| `True/False/None` | `true/false/null` | |
| `lambda x: ...` | `x => ...` | |
| `and / or / not` | `&& / \|\| / !` | |
| `x is None` | `x == null` | |
| `isinstance(x, str)` | `typeof x === 'string'` | |
| `json.dumps(d)` | `JSON.stringify(d)` | |
| `dict(**kw)` / 字面量 | 对象字面量 `{ }` | py 的 `True` 要写成 `true` |

---

## 四、实战：拿酷我走一遍（左边 py，右边 js）

用 `yy/[音]酷我.py` ↔ `src/utils/musicSdk/py/sources/kuwo.js` 对照着看，最直观。

### 4.1 搜索（py `searchContent` → js `musicSearch.search`）

py：

```python
def searchContent(self, key, quick, pg=1):
    wd = quote(key)
    page_num = (int(pg) - 1) * 30
    url = f"https://search.kuwo.cn/r.s?client=kt&pn={page_num}&rn=30&all={wd}&vipver=1&ft=artist&encoding=utf8&rformat=json&mobi=1"
    r = requests.get(url, headers=headers, timeout=10)
    data = r.json()
    if data.get('abslist'):
        for item in data['abslist']:
            video = {"vod_id": str(aid), "vod_name": item.get('ARTIST', '')}
```

js：

```js
async search(str, page = 1, limit = PAGE_SIZE) {
  const keyword = String(str || '').trim()
  if (!keyword) return { list: [], allPage: 1, total: 0, limit, source: id }
  const wd = encodeURIComponent(keyword)
  const offset = (page - 1) * PAGE_SIZE
  const url = `${SEARCH}/r.s?client=kt&pn=${offset}&rn=${PAGE_SIZE}&all=${wd}&vipver=1&ft=music&encoding=utf8&rformat=json&mobi=1`
  const data = await _getJson(url, REF_HEADERS)
  const abs = data.abslist || []
  const list = []
  for (const item of abs) {
    const rid = String(item.MUSICRID || item.DC_TARGETID || '').replace(/^MUSIC_/, '')
    if (!rid) continue
    list.push(makeMusicInfo(id, {
      name: unescapeHtml(item.NAME || item.SONGNAME || ''),
      singer: unescapeHtml(item.ARTIST || ''),
      songmid: `${id}~${rid}`,        // ← 前缀，播放链路靠它找源
      albumName: unescapeHtml(item.ALBUM || ''),
      img: _cover(item.web_albumpic_short),
    }))
    if (list.length >= limit) break
  }
  return { list, allPage: Math.max(1, Math.ceil(total / PAGE_SIZE)), total, limit, source: id }
}
```

**移植必改的一处**：`ft=artist` 改成 `ft=music`。py 是给影视 App 用的，
搜出来是「歌手」条目；LX 搜索要的是「歌」，必须是 `ft=music`。

### 4.2 取链（py `playerContent` → js `getMusicUrl`）

py：

```python
quality_list = [("无损FLAC", 2000, "flac"), ("高品质320K", 320, "mp3"), ("标准128K", 128, "mp3")]
for quality_name, bitrate, format_type in quality_list:
    api_url = f"https://nmobi.kuwo.cn/mobi.s?...&rid={rid}&bitrate={bitrate}&format={format_type}"
    r = requests.get(api_url, headers=headers, timeout=5)
    if data['data'].get('url'):
        qualities.append((quality_name, data['data']['url']))
...
result["header"] = {"User-Agent": "...", "Referer": "https://www.kuwo.cn/"}
```

js：

```js
const QUALITY_LIST = [['2000', 'flac'], ['320', 'mp3'], ['128', 'mp3']]

const _getSongUrl = async(rid) => {
  const clean = String(rid || '').replace(/^MUSIC_/, '')
  if (!clean) return ''
  for (const [bitrate, format] of QUALITY_LIST) {
    const url = `${NMOBI}/mobi.s?f=web&user=0&source=kwplayer_ar_4.4.2.7_B_nuoweida_vh.apk&type=convert_url_with_sign&rid=${clean}&bitrate=${bitrate}&format=${format}`
    const data = await _getJson(url, NMOBI_HEADERS)
    const u = data && data.data && data.data.url
    // 酷我在无版权/无权限时会把 url 返回成字符串 "None"，必须校验是 http 链接
    if (typeof u === 'string' && /^https?:\/\//.test(u)) return u
  }
  return ''
}

const getMusicUrl = (songInfo, type) => {
  const payload = songInfo.songmid.slice(songInfo.songmid.indexOf('~') + 1)
  return {
    promise: (async() => {
      const url = await _getSongUrl(payload)
      if (!url) throw new Error('fail')
      setPlayHeaders(url, REF_HEADERS)   // ← py 的 result["header"] 在这里用
      return { url, type: '128k' }
    })(),
  }
}
```

注意 `setPlayHeaders(url, headers)` 是二开加的：酷我这类站的音频直链**必须带 Referer**
否则 403。它把请求头暂存起来，播放器（rntp）取链时自动挂到请求上。
你的源如果 py 里有 `result["header"]`，照抄进 `setPlayHeaders` 就行。

### 4.3 歌单（py `homeContent` + `categoryContent` → js `songList`）

py 的「分类」和「某分类下的列表」在 LX 里拆成两个方法：

```js
const songList = {
  sortList: [{ name: '默认', tid: 'recommend', id: 'default' }],
  async getTags() {                       // ← py 的 homeContent，返回分类
    const tags = [{
      name: '地区/类型',
      list: CATEGORIES.map(([n, tid]) => ({ parent_id: tid, parent_name: n, id: tid, name: n, source: id })),
    }]
    return { tags, hotTag: tags[0].list, source: id }
  },
  async getList(sortId = 'default', tagId = '1', page = 1) {   // ← py 的 categoryContent，返回「卡片」
    const artists = await _getArtists(tagId, page)
    const list = artists.map(a => ({
      id: `a~${a.id}`, name: a.name, author: '歌手', source: id, img: a.pic,   // id 随便定义，getListDetail 能反解即可
    }))
    return { list, total: list.length, page, limit: PAGE_SIZE, maxPage: 100, key: id, source: id, tagId, sortId }
  },
  async getListDetail(listId, page = 1) { // ← py 的 detailContent，返回卡片里的歌
    const m = /^a~(.+)$/.exec(listId)
    if (!m) return { list: [], ... }
    const songs = await _getArtistSongs(m[1], page)
    const list = songs.map(s => makeMusicInfo(id, { name: s.name, singer: '酷我音乐', songmid: `${id}~${s.rid}`, albumName: s.album, img: s.pic }))
    return { list, total: songs.length, page, limit: PAGE_SIZE, maxPage: 10, key: listId, id: listId, source: id, info: { name: '歌手歌曲' } }
  },
}
```

py 里 `_get_artist_songs` 一次翻 10 页凑 300 首的做法，js 里改成**单页 + getListDetail 翻页**——
LX 的列表本来就是滚动分页的，不需要一次拉全。

### 4.4 歌词

py 的 SSA 字幕那一大段（`_create_ssa_subtitle`）**整个删掉**，那是给影视 App 显示字幕用的。
LX 要标准 LRC：

```js
const _toLrc = (lrclist) => {
  if (!Array.isArray(lrclist)) return ''
  const fmt = (t) => {
    const sec = parseFloat(t) || 0
    const m = Math.floor(sec / 60)
    const s = (sec % 60).toFixed(2)
    return `[${String(m).padStart(2, '0')}:${s.padStart(5, '0')}]`
  }
  return lrclist.map(l => `${fmt(l.time)}${l.lineLyric || ''}`).join('\n')
}
```

遇到汽水那种 krc 逐字格式（`[14690,6530]<0,210,0>故…`）要多一步解析转 LRC，
可以参照 `sources/qishui.js` 里的 `_krcToLrc`。

---

## 五、每加一个源，要改的 7 个文件

| # | 文件 | 改什么 |
|---|---|---|
| 1 | `src/utils/musicSdk/py/sources/你的源.js` | 新建，按第四节写 |
| 2 | `src/utils/musicSdk/py/index.js` | 加 import + 花名册加一行 |
| 3 | `src/utils/musicSdk/api-source-info.ts` | 加音质支持 |
| 4 | `src/types/common.d.ts` | 源 id 加进联合类型 |
| 5 | `src/utils/musicSdk/index.js` | `excludeSource` 加源 id |
| 6 | `src/screens/Home/Views/Setting/settings/Basic/Source.tsx` | `PY_SOURCE_IDS` 加源 id |
| 7 | `src/lang/zh-cn.json` `zh-tw.json` `en-us.json` | **三个都要加**源名称 |

示例（以加一个 `pyxxx` 为例）：

```js
// 2. py/index.js
import xxx from './sources/xxx'
const sources = { /* ...原有... */ pyxxx: xxx }
```

```ts
// 3. api-source-info.ts
{ id: 'pyxxx', name: 'XX音乐', disabled: false, supportQualitys: { pyxxx: ['128k'] } },
```

```ts
// 4. common.d.ts（联合类型里追加）
| 'pyaiting' | 'pyqishui' | 'pyxxx'
```

```js
// 5. musicSdk/index.js
const excludeSource = ['xm', 'alist', 'xiaiai', /* ...原有... */, 'pyxxx']
```

```js
// 6. Source.tsx
const PY_SOURCE_IDS = ['pyjuhe', /* ...原有... */, 'pyxxx']
```

```json
// 7. 三个语言文件都要加（漏任何一个，tsc 直接报错）
"source_real_pyxxx": "XX音乐",
"source_alias_pyxxx": "XX音乐",
```

> 第 7 条为什么是三个：`Message` 类型是 zh-cn/zh-tw/en-us 三本词典的**交集**，
> 只加中文，`t('source_real_pyxxx')` 在切换器里会 TS2345 报错。
> 第 5 条为什么排除：py 源多是 HTML 抓取或需签名的外部接口，
> 放进「默认音源」聚合搜索会拖慢全局检索且容易失败，所以只作为独立搜索源用。

---

## 六、不装 App 先自测（30 秒验证 90%）

改完 js 先别急着打包，用 Node 直跑源模块，能真实取链并拉 2KB 音频校验：

```bash
cd /f/Android/xm/_pytest
bash sync.sh                          # 把项目里的 js 同步过来
node run.mjs pyxxx 关键词             # 例：node run.mjs pyqishui 晴天
```

输出 `取链 206 audio/* 2048B` 才算真通——**「拿到 URL」不算成功，URL 可能是 403 的死链**。
通过后再打包，省一轮 2 分钟的编译。

---

## 七、十大坑（按踩坑频率排序）

1. **`makeMusicInfo(id, {...})` 第一个参数必须是本源 id**，不是歌单 id。
   传错的表现：`Cannot read property 'getMusicUrl' of undefined`。
2. **`cache: 'no-store'` 会要命**：whatwg-fetch 在 no-store 时会给 GET 自动追加 `_=时间戳`，
   把 URL 参数拼坏，接口签名失效（千千音乐 `errno 22001 签名错误` 的真因）。
   util 的 httpGet 已固定 `cache: 'default'`，自己写请求别改。
3. **中文 MD5 用 util 的 `md5()`**，别用框架的 toMD5——它底层按 charCode 取字节，中文会算错。
4. **长页面取正文用 `binary: true`**：DJ 源的播放页正文在 95KB 之后，`resp.text()` 取不全。
5. **Referer 必须 `setPlayHeaders`**：酷我/DJ/枫叶的音频直链不带 Referer 直接 403。
6. **`str.replace` 全量替换要加 `/g`**：JS 默认只换第一个，`'$#'.replace` 这类清洗会漏。
7. **`getMusicUrl` / `getLyric` 返回 `{ promise }` 对象**，不是 Promise；`getPic` 才直接返回 Promise。
8. **songmid 一律 `${源id}~` 前缀**，getMusicUrl 里切回来，两边必须对得上。
9. **榜单 id 必须是 `${源id}__${榜id}`**：排行榜核心代码用 `id.split('__')` 反解源名。
   漏前缀的惨状：榜单点进去报错 → 取链失败 → **自动换源**，表现是「点 A 源的歌，播出 B 源的同名歌」。
10. **试听判定看 `audition_info` 这类字段，别用 `playable_range`**：后者是「高潮片段」标记，
    完整版也有，汽水音乐上用它会 5 首错 3 首。

---

## 八、改完之后：重打包（一条命令，约 2 分钟）

```bash
# 1. 先过类型检查（第 7 条漏语言文件这里会报出来）
cd /f/Android/xm/lx-music-mobile && npx tsc --noEmit

# 2. 打包
cd android
JAVA_HOME="C:/Program Files/Eclipse Adoptium/jdk-17.0.19.10-hotspot" ./gradlew assembleRelease

# 3. 覆盖安装到模拟器/手机（-d 允许版本号降级覆盖）
adb install -r -d app/build/outputs/apk/release/lx-music-mobile-v1.9.1-universal.apk
```

> JAVA_HOME 必须显式指到 JDK17，系统默认那个是 JDK11，会构建失败。

---

## 九、真想「以后永不编译 App」：远程源方案

如果你受够了每次源失效都要重打包，唯一可行的路是**把源逻辑放到服务器**：

```
App（内置一个「远程源」模块）──HTTP──▶ 你的飞牛 NAS（Docker）
                                        ├─ 源清单 / 搜索 / 歌单 / 取链 全在服务端算
                                        └─ py 变了只改服务端，App 不用动
```

- 你已经有飞牛 NAS + Docker + FastAPI 的先例（小爱音乐取链就是走这条），基础设施是现成的。
- App 侧只要加一个源类型 + 一个配置页（填服务器地址），是一次性工作量。
- 代价：NAS 要常开；断网时远程源不可用（可加本地缓存兜底）。
- py 仍然要翻成 js——不过是翻成**跑在 Node 里的 js**，约束更少（没有 QuickJS 白名单、
  没有 RN fetch 的缓存怪癖），反而比现在更好维护。

要做的话说一声，我来搭。

---

## 十、源失效时的排查三步（最常用）

某个源突然搜不出歌 / 播不了，这样定位：

```bash
# 1. 用 curl 复现你 js 里那个请求，看返回什么
curl -s 'https://接口地址' -H 'Referer: https://站点/' | head -c 500
# 返回 403/签名错/空数组 → 是接口变了，不是 App 的问题

# 2. 对照 py 源里的 URL 和参数，看是不是站点改了签名规则/加了参数
# 3. 改 js → 进 _pytest 跑 harness 验证 → 重打包
```

判断「是源站挂了还是你改坏了」的标准：**同一个接口用 curl 直接访问也不行 → 源站的事**，
App 侧不用动；curl 好好的但 App 里不行 → 才是 js 移植的问题，按第七节逐条查。
