// 小爱音乐 排行榜（爱听网 22a5 的真·音乐榜：TOP/新歌/抖音/快手/酷我/欧美/粤语…共 34 个）
//
// 数据来自自建服务端（server/server.py 的 /xiaoai/* 路由）：
//   GET {base}/xiaoai/ranks         真榜单列表（id 已预编码为 <源key>~~<页面路径>）
//   GET {base}/songs?url=<bangid>   取某榜单的歌曲
// 注：/xiaoai/boards 是「目录类分类」（歌单/专辑/歌手/MV），需要二次展开，
//     排行榜点歌即播，故排行榜走 /xiaoai/ranks。
//
// 榜单 id 是服务端页面路径（如 /list/top.html），作为 bangid 透传给服务端。
// 契约与 kg/kw 的 leaderboard 一致：getBoards() + getList(bangid, page)。

import { httpFetch } from '../../request'
import { getXiaoaiConfig } from './config'
import { makeMusicInfo } from '../py/util'

const id = 'xiaiai'

const fromServerItem = (it) => makeMusicInfo(id, {
  name: it.name || '',
  singer: it.singer || '',
  songmid: it.id,            // 服务端已返回播放载荷（或 22a5 歌曲页 URL），/xiaoai/play 直接消费
  albumName: '',
  img: it.pic || '',
  isVideo: it.flag === 'MV',
})

export default {
  listDetailLimit: 100,
  list: [],
  async getBoards() {
    const b = getXiaoaiConfig()
    if (!b.base) throw new Error('小爱音乐未配置服务器地址')
    const { body, statusCode } = await httpFetch(`${b.base}/xiaoai/ranks`, { method: 'GET', timeout: 20000 }).promise
    if (statusCode !== 200) throw new Error(`获取榜单失败 HTTP ${statusCode}`)
    const list = (body?.list || []).map(it => ({
      id: `xiaiai__${it.id}`,
      name: it.name || '未知榜单',
      bangid: it.id,
    }))
    this.list = list
    return { list, source: 'xiaiai' }
  },
  async getList(bangid, page) {
    const b = getXiaoaiConfig()
    if (!b.base) throw new Error('小爱音乐未配置服务器地址')
    const { body, statusCode } = await httpFetch(
      `${b.base}/songs?url=${encodeURIComponent(bangid)}&page=${page}`,
      // 服务端首次抓 22a5 需过人机验证握手（实测 8~10s），留足时间；命中缓存时秒回
      { method: 'GET', timeout: 60000 },
    ).promise
    if (statusCode !== 200) throw new Error(body?.error || `获取榜单歌曲失败 HTTP ${statusCode}`)
    // 排行榜点歌即播：万一上游混入卡片（歌单/歌手），直接剔除，避免点了放不出来
    const list = (body?.list || []).filter(it => !it.kind || it.kind === 'song').map(fromServerItem)
    return {
      total: body?.total || list.length,
      list,
      limit: 100,
      page,
      source: 'xiaiai',
    }
  },
}
