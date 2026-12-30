import { httpFetch } from '../../request'
import settingState from '@/store/setting/state'

// 内置直连酷狗取链（TVBox csp_Kugou / KG.jar 的 getKugouMusicPlayUrl 思路）
// 不依赖任何外部「自定义音源」脚本：直接调酷狗移动端播放信息接口拿 url。
// 参考 Kugou.java:
//   JSONObject obj = ...l("https://m.kugou.com/app/i/getSongInfo.php?cmd=playInfo&hash=" + hash)
//   url = !TextUtils.isEmpty(obj.optString("url")) ? obj.optString("url") : obj.optJSONArray("backup_url").optString(0)

const MOBILE_UA =
  'Mozilla/5.0 (Linux; Android 12; Pixel 6) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/117.0.0.0 Mobile Safari/537.36'

// [二开] 服务端地址：优先 kugou.base，留空则复用 xiaiai.base（两者指向同一台 xiaoai-server）
const getServerBase = () => {
  const raw = settingState.setting
  const b = (raw['kugou.base'] || raw['xiaiai.base'] || '').replace(/\/+$/, '')
  return b
}

// [二开] 直连失败时回退到自建服务端 /kg/play 取链（修复“很多歌不能播”）
const fallbackToServer = async (hash) => {
  const b = getServerBase()
  if (!b) throw new Error('直连与服务器均取链失败：未配置服务器地址')
  const { body, statusCode } = await httpFetch(`${b}/kg/play?id=${encodeURIComponent(hash)}`, { method: 'GET', timeout: 20000 }).promise
  if (statusCode !== 200 || !body?.url) throw new Error(body?.error || '服务器未返回播放地址')
  return { url: body.url, type: '128k' }
}

const getPlayUrl = (body) => {
  if (!body || typeof body !== 'object') return ''
  if (body.url) return body.url
  if (Array.isArray(body.backup_url) && body.backup_url.length) return body.backup_url[0]
  if (body.data) {
    if (body.data.play_url) return body.data.play_url
    if (body.data.url) return body.data.url
  }
  if (body.play_url) return body.play_url
  return ''
}

const getMusicUrl = (songInfo, type) => {
  const hash = songInfo.hash
  const url = `https://m.kugou.com/app/i/getSongInfo.php?cmd=playInfo&hash=${hash}`
  const requestObj = httpFetch(url, {
    headers: {
      'User-Agent': MOBILE_UA,
      Referer: 'https://m.kugou.com/',
    },
  })
  return {
    promise: (async() => {
      // [二开] 服务器优先：服务端 /kg/play 带死链探测（VIP 歌直连会拿到 403 死链，
      // 只有服务端能探测拦截并回落 60s 试听），直连仅作服务器不可用时的兜底
      const b = getServerBase()
      if (b) {
        try {
          const { body, statusCode } = await httpFetch(
            `${b}/kg/play?id=${encodeURIComponent(hash)}`,
            { method: 'GET', timeout: 20000 },
          ).promise
          if (statusCode === 200 && body?.url) return { url: body.url, type: '128k' }
        } catch (_) { /* 服务器异常，走直连兜底 */ }
      }
      try {
        const { body } = await requestObj.promise
        const playUrl = getPlayUrl(body)
        if (playUrl) {
          // 播放器契约：必须 resolve { url, type } 对象（见 src/core/music/utils.ts 的 .then(({ url, type }) => ...)）
          return { url: playUrl, type: '128k' }
        }
      } catch (_) { /* 直连异常，走服务端兜底 */ }
      // [二开] 直连无有效地址或异常 → 回退自建服务端 /kg/play（修复“很多歌不能播”）
      return fallbackToServer(hash)
    })(),
    cancelHttp() {
      requestObj.cancelHttp()
    },
  }
}

export default {
  getMusicUrl,
}
