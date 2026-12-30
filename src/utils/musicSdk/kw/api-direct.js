import { httpFetch } from '../../request'
import settingState from '@/store/setting/state'

// 内置直连酷我取链（TVBox csp_Kuwo / 酷我公开 anti.s 接口思路）
// 不依赖任何外部「自定义音源」脚本：直接调酷我 anti.s 反链接口拿 url。
// 参考 kuwoMusicApi：playUrl -> http://www.kuwo.cn/api/v1/www/music/playUrl
// 这里用更稳的免签反链接口 antiserver.kuwo.cn/anti.s

const MOBILE_UA =
  'Mozilla/5.0 (Linux; Android 12; Pixel 6) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/117.0.0.0 Mobile Safari/537.36'

// [二开] 服务端地址：优先 kuwo.base，留空则复用 xiaiai.base（两者指向同一台 xiaoai-server）
const getServerBase = () => {
  const raw = settingState.setting
  const b = (raw['kuwo.base'] || raw['xiaiai.base'] || '').replace(/\/+$/, '')
  return b
}

// [二开] 直连失败时回退到自建服务端 /kw/play 取链（修复无自定义音源时酷我无法播放）
const fallbackToServer = async (rid) => {
  const b = getServerBase()
  if (!b) throw new Error('直连与服务器均取链失败：未配置服务器地址')
  const { body, statusCode } = await httpFetch(`${b}/kw/play?id=${encodeURIComponent(rid)}`, { method: 'GET', timeout: 20000 }).promise
  if (statusCode !== 200 || !body?.url) throw new Error(body?.error || '服务器未返回播放地址')
  return { url: body.url, type: '128k' }
}

const getPlayUrl = (body) => {
  if (!body || typeof body !== 'object') return ''
  if (body.url) return body.url
  if (body.data && body.data.url) return body.data.url
  return ''
}

const getMusicUrl = (songInfo, type) => {
  const rid = songInfo.songmid || songInfo.hash || songInfo.musicid
  const url = `https://antiserver.kuwo.cn/anti.s?type=convert_url&rid=MUSIC_${rid}&format=mp3&response=url`
  const requestObj = httpFetch(url, {
    headers: {
      'User-Agent': MOBILE_UA,
      Referer: 'https://www.kuwo.cn/',
    },
  })
  // [二开] 带 name/singer：VIP 歌（anti.s 只给 11s 试听片段）需服务端跨源/换版本兜底
  const nm = encodeURIComponent(songInfo.name || '')
  const sg = encodeURIComponent(songInfo.singer || '')
  return {
    promise: (async() => {
      // [二开] 服务器优先：服务端 /kw/play 带试听探测（VIP 歌直连会拿到 11s 试听片段，
      // 只有服务端能探测拦截并跨源找完整版），直连仅作服务器不可用时的兜底
      const b = getServerBase()
      if (b) {
        try {
          const { body, statusCode } = await httpFetch(
            `${b}/kw/play?id=${encodeURIComponent(rid)}&name=${nm}&singer=${sg}`,
            { method: 'GET', timeout: 30000 },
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
      // [二开] 直连无有效地址或异常 → 回退自建服务端 /kw/play（修复无音源时酷我无法播放）
      return fallbackToServer(rid)
    })(),
    cancelHttp() {
      requestObj.cancelHttp()
    },
  }
}

export default {
  getMusicUrl,
}
