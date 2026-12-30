// [二开] py 源共享工具
// 把 TVBox py 源依赖的 Python 能力（base64、MD5、requests GET/POST、HTML 正则抽取）
// 用 React Native 可用的等价实现封装起来，方便各源模块直接移植 py 逻辑。

import { httpFetch } from '../../request'

// ---------------------------------------------------------------------------
// base64（标准，带 padding）—— 对应 Python 的 base64.b64encode / b64decode
// ---------------------------------------------------------------------------
export const b64encode = (str) => Buffer.from(str, 'utf-8').toString('base64')
export const b64decode = (str) => Buffer.from(str, 'base64').toString('utf-8')

// ---------------------------------------------------------------------------
// urlsafe base64（无 padding）—— 对应 Python 的 base64.urlsafe_b64encode(...).rstrip("=")
// ---------------------------------------------------------------------------
export const b64urlEncode = (str) =>
  Buffer.from(str, 'utf-8').toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
export const b64urlDecode = (str) => {
  let s = String(str).replace(/-/g, '+').replace(/_/g, '/')
  while (s.length % 4) s += '='
  return Buffer.from(s, 'base64').toString('utf-8')
}

// ---------------------------------------------------------------------------
// MD5（十六进制小写）—— 对应 Python 的 hashlib.md5(s.encode("utf-8")).hexdigest()
//
// 为什么不直接用框架的 toMD5：它底层是 react-native-quick-md5，JSI 注入失败时会退化到
// spark-md5 的字符串分支，那里按 charCode & 0xff 取字节，中文（>255）会被截断，
// 算出来的摘要与 UTF-8 的不一致 —— 表现就是千千音乐接口一直报「签名错误:sign无效」。
// 这里自带一份按 UTF-8 取字节的实现，结果与 hashlib 完全一致，不依赖任何原生模块。
// ---------------------------------------------------------------------------
const _MD5_SHIFT = [
  7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22,
  5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20,
  4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23,
  6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21,
]
const _MD5_K = (() => {
  const k = new Array(64)
  for (let i = 0; i < 64; i++) k[i] = Math.floor(Math.abs(Math.sin(i + 1)) * 4294967296)
  return k
})()

// UTF-8 编码为字节数组（不依赖 Buffer / TextEncoder，兼容代理对）
const _utf8Bytes = (str) => {
  const s = String(str)
  const out = []
  for (let i = 0; i < s.length; i++) {
    let c = s.charCodeAt(i)
    if (c >= 0xd800 && c <= 0xdbff && i + 1 < s.length) {
      const c2 = s.charCodeAt(i + 1)
      if (c2 >= 0xdc00 && c2 <= 0xdfff) {
        c = ((c - 0xd800) << 10) + (c2 - 0xdc00) + 0x10000
        i++
      }
    }
    if (c < 0x80) out.push(c)
    else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 0x3f))
    else if (c < 0x10000) out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 0x3f), 0x80 | (c & 0x3f))
    else out.push(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 0x3f), 0x80 | ((c >> 6) & 0x3f), 0x80 | (c & 0x3f))
  }
  return new Uint8Array(out)
}

const _md5Bytes = (bytes) => {
  const len = bytes.length
  // 补位：0x80 + 补齐到 56 (mod 64) + 8 字节长度
  const buf = new Uint8Array((((len + 8) >> 6) + 1) << 6)
  buf.set(bytes)
  buf[len] = 0x80
  const dv = new DataView(buf.buffer)
  const bitLen = len * 8
  dv.setUint32(buf.length - 8, bitLen >>> 0, true)
  dv.setUint32(buf.length - 4, Math.floor(bitLen / 4294967296), true)

  let a0 = 0x67452301
  let b0 = 0xefcdab89
  let c0 = 0x98badcfe
  let d0 = 0x10325476

  for (let off = 0; off < buf.length; off += 64) {
    let A = a0
    let B = b0
    let C = c0
    let D = d0
    for (let i = 0; i < 64; i++) {
      let F
      let g
      if (i < 16) {
        F = (B & C) | (~B & D)
        g = i
      } else if (i < 32) {
        F = (D & B) | (~D & C)
        g = (5 * i + 1) % 16
      } else if (i < 48) {
        F = B ^ C ^ D
        g = (3 * i + 5) % 16
      } else {
        F = C ^ (B | ~D)
        g = (7 * i) % 16
      }
      F = (F + A + _MD5_K[i] + dv.getInt32(off + g * 4, true)) | 0
      A = D
      D = C
      C = B
      const s = _MD5_SHIFT[i]
      B = (B + ((F << s) | (F >>> (32 - s)))) | 0
    }
    a0 = (a0 + A) | 0
    b0 = (b0 + B) | 0
    c0 = (c0 + C) | 0
    d0 = (d0 + D) | 0
  }

  const out = new DataView(new ArrayBuffer(16))
  out.setInt32(0, a0, true)
  out.setInt32(4, b0, true)
  out.setInt32(8, c0, true)
  out.setInt32(12, d0, true)
  let hex = ''
  for (let i = 0; i < 16; i++) hex += (out.getUint8(i) + 0x100).toString(16).slice(1)
  return hex
}

export const md5 = (str) => _md5Bytes(_utf8Bytes(str))

// ---------------------------------------------------------------------------
// HTTP 封装（基于 lx-music 的 httpFetch：默认 15s 超时、自动 JSON 解析、
// 非 JSON 响应保留为字符串；RN fetch 会自动处理 gzip 解压，无需手动 gunzip）
// ---------------------------------------------------------------------------
export const httpGet = async(url, headers = {}, timeout, extra) => {
  // 注意：cache 不能是 'no-store' / 'no-cache'！
  // 框架底层是 whatwg-fetch，它对 GET 请求在 cache 为 no-store/no-cache 时会往 URL
  // 末尾追加 `_=<时间戳>`（用于绕过缓存）。这样服务端收到的参数就多了一个 `_`，
  // 凡是「参数排序后做签名」的接口（如千千音乐 sign）都会报「签名无效」。
  // 这里统一用 'default'，保证 URL 原样发出。
  const options = { headers, cache: 'default', ...(extra || {}) }
  if (timeout) options.timeout = timeout
  const resp = await httpFetch(url, options).promise
  // 只在异常时打日志，方便在真机 logcat 里定位（正常请求不打印，避免刷屏）
  if (resp.statusCode !== 200) {
    console.log('[py:get] http', resp.statusCode, url.slice(0, 100))
  }
  return resp.body
}

export const httpPostForm = async(url, form, headers = {}, timeout) => {
  const options = { method: 'post', form, headers }
  if (timeout) options.timeout = timeout
  const { body } = await httpFetch(url, options).promise
  return body
}

// POST JSON —— 对应 py 的 requests.post(url, data=json.dumps(...), headers={...json})
// 框架的 request 层会把 body 自动 JSON.stringify 并补 Content-Type，
// 这里显式给 Content-Type 是为了兼容「服务端按字符集判断编码」的接口（汽水音乐）。
export const httpPostJson = async(url, data, headers = {}, timeout) => {
  const options = {
    method: 'post',
    cache: 'default',
    headers: { 'Content-Type': 'application/json; charset=utf-8', ...headers },
    // 这里必须自己序列化：request 层只对 Content-Type 严格等于 'application/json'
    // 的请求做 stringify，带 charset 的不会自动处理。
    body: typeof data === 'string' ? data : JSON.stringify(data),
  }
  if (timeout) options.timeout = timeout
  const { body, statusCode } = await httpFetch(url, options).promise
  if (statusCode !== 200) console.log('[py:post] http', statusCode, url.slice(0, 100))
  return body
}

// ---------------------------------------------------------------------------
// HTML 正则抽取（替代 py 的 BeautifulSoup / PyQuery）
// ---------------------------------------------------------------------------
// 取所有匹配（返回 match 数组）
export const matchAll = (re, str) => {
  const out = []
  let m
  // 克隆正则避免 lastIndex 串扰
  const reClone = new RegExp(re.source, re.flags.includes('g') ? re.flags : re.flags + 'g')
  // eslint-disable-next-line no-cond-assign
  while ((m = reClone.exec(str)) != null) {
    out.push(m)
    if (m.index === reClone.lastIndex) reClone.lastIndex++
  }
  return out
}

// 取第一个匹配
export const matchOne = (re, str) => {
  const m = new RegExp(re.source, re.flags.replace('g', '')).exec(str)
  return m || null
}

// 解码 HTML 实体（&amp; &nbsp; &#39; 等），对齐 py 的 html.unescape
export const unescapeHtml = (str) => {
  if (!str) return str
  return String(str)
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&nbsp;/g, ' ')
}

// ---------------------------------------------------------------------------
// 旧格式 MusicInfo 构造（框架 toNewMusicInfo 会再转换）
// ---------------------------------------------------------------------------
export const makeMusicInfo = (source, {
  name,
  singer = '',
  songmid,
  albumName = '',
  img = '',
  lrc = null,
  isVideo = false,
}) => ({
  name,
  singer,
  source,
  songmid,
  albumId: '',
  interval: '',
  albumName,
  lrc,
  img,
  otherSource: null,
  isVideo,
  // py 源都是直链，统一标 128k 即可
  types: [{ type: '128k', size: '' }],
  _types: { '128k': { size: '' } },
  typeUrl: {},
})
