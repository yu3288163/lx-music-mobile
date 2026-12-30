// [二开] py 源播放请求头缓存
//
// 问题：lx-music 播放链路在 core/music/utils.ts 的 handleGetOnlineMusicUrl 处，
// 只解构了 getMusicUrl 返回的 { url, type }，把 headers 等额外字段丢弃了。
// 而 rntp（本仓库 fork）的 Track.java 原生支持 headers（setDefaultRequestProperties），
// 可用来携带 Referer 等防盗链请求头。
//
// 解决：getMusicUrl 把需要的播放请求头以「音频直链 url」为 key 暂存到这里，
// plugins/player/playList.ts 的 buildTracks 在拼 Track 时回查并挂到 track.headers。
// 这样无需改动播放链路的众多调用点，且对既有源零影响（没有缓存项就不挂 headers）。

const MAX = 400
const cache = new Map()

export const setPlayHeaders = (url, headers) => {
  if (!url || !headers || !Object.keys(headers).length) return
  if (cache.size >= MAX) {
    // 简单的 FIFO 淘汰，避免直链无限增长
    const firstKey = cache.keys().next().value
    if (firstKey != null) cache.delete(firstKey)
  }
  cache.set(url, headers)
}

export const getPlayHeaders = (url) => {
  if (!url) return undefined
  return cache.get(url)
}
