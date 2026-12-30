// [二开] TVBox音乐 排行榜
//
// 数据来自自建服务端（server/server.py）：
//   GET {base}/boards                    列出所有 py 源的分类（榜单）
//   GET {base}/songs?url=<源key>~~<type_id>&page=  取某榜单的歌曲
//
// 榜单 id 约定：bangid = "<源key>~~<type_id>"（服务端已编码），App 侧原样透传；
// getList 时从 bangid 取出 <源key> 写进 songmid，播放链路才能定位到具体 py 源。
// 契约与 kg/kw 的 leaderboard 一致：getBoards() + getList(bangid, page)。

import { httpFetch } from '../../request'
import { getBase } from './config'
import { b64urlEncode, makeMusicInfo } from '../py/util'

const id = 'tvbox'

const _encode = (src, flag, sid) => `${id}~${src}~${b64urlEncode(JSON.stringify({ f: flag || '', i: sid || '' }))}`

const fromServerItem = (it, src) => makeMusicInfo(id, {
  name: it.name || '',
  singer: it.singer || '',
  songmid: _encode(src, it.flag, it.id),
  albumName: it.srcName || '',
  img: it.pic || '',
  isVideo: it.flag === 'MV',
})

export default {
  listDetailLimit: 100,
  list: [],
  async getBoards() {
    const b = getBase()
    if (!b) throw new Error('未配置 TVBox 服务器地址（设置 → TVBox音乐）')
    const { body, statusCode } = await httpFetch(`${b}/boards`, { method: 'GET', timeout: 20000 }).promise
    if (statusCode !== 200) throw new Error(body?.error || `获取榜单失败 HTTP ${statusCode}`)
    const list = (body?.list || []).map(it => ({
      id: `tvbox__${it.id}`,
      name: it.name || '未知榜单',
      bangid: it.id,
    }))
    this.list = list
    return { list, source: 'tvbox' }
  },
  async getList(bangid, page) {
    const b = getBase()
    if (!b) throw new Error('未配置 TVBox 服务器地址（设置 → TVBox音乐）')
    const [src] = bangid.split('~~')
    const { body, statusCode } = await httpFetch(
      `${b}/songs?url=${encodeURIComponent(bangid)}&page=${page}`,
      { method: 'GET', timeout: 30000 },
    ).promise
    if (statusCode !== 200) throw new Error(body?.error || `获取榜单歌曲失败 HTTP ${statusCode}`)
    const list = (body?.list || []).map(it => fromServerItem(it, src))
    return {
      total: body?.total || list.length,
      list,
      limit: 100,
      page,
      source: 'tvbox',
    }
  },
}
