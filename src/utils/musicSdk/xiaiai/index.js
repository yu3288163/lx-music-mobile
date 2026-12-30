// [二开] 小爱音乐（爱听音乐网 22a5.com，经自建服务端取链）
//
// 服务器（server/server.py 内的 /xiaoai/* 路由，与 TVBox 网关共用 8899 端口）暴露：
//   GET /xiaoai/test       连接测试
//   GET /xiaoai/search     仅在爱听网内搜索
//   GET /xiaoai/play       取爱听网歌曲直链（附 header / 歌词）
//   GET /xiaoai/boards     精选爱听网榜单（TOP热歌榜/新歌榜/歌单/新碟/电台/高清MV/歌手）
//   GET /songs             取某榜单的歌曲（与小爱 /xiaoai/boards 配套）
//
// 服务器地址在 App「设置 → 小爱音乐」里手动填写，代码内不写死；改地址无需重新打包。
// songmid 约定：榜单/搜索返回的歌曲 id 即播放载荷（或 22a5 歌曲页 URL），
//   getMusicUrl 直接丢给 /xiaoai/play 解析，无需自己拼装。

import { httpFetch } from '../../request'
import { getXiaoaiConfig } from './config'
import { setPlayHeaders } from '../py/playHeaders'
import { makeMusicInfo } from '../py/util'
import leaderboard from './leaderboard'

const id = 'xiaiai'
const name = '小爱音乐'
const PAGE_SIZE = 30
const TIMEOUT = { search: 30000, play: 30000 }

const _get = async(path, timeout = 20000) => {
  const cfg = getXiaoaiConfig()
  const base = cfg.base
  if (!base) throw new Error('未配置小爱音乐服务器地址（设置 → 小爱音乐）')
  const { body, statusCode } = await httpFetch(`${base}${path}`, { method: 'GET', timeout }).promise
  if (statusCode !== 200) throw new Error(body?.error || `服务器返回 HTTP ${statusCode}`)
  return body || {}
}

const _fromSong = (it) => makeMusicInfo(id, {
  name: it.name || '',
  singer: it.singer || '',
  songmid: it.id,           // 服务端已返回播放载荷（或 22a5 歌曲页 URL），/xiaoai/play 直接消费
  albumName: '',
  img: it.pic || '',
})

// ---------------------------------------------------------------------------
// 搜索（仅在爱听网 22a5 内）
// ---------------------------------------------------------------------------
const musicSearch = {
  limit: PAGE_SIZE,
  async search(str, page = 1, limit = PAGE_SIZE) {
    const keyword = String(str || '').trim()
    if (!keyword) return { list: [], allPage: 1, total: 0, limit, source: id }
    const d = await _get(`/xiaoai/search?key=${encodeURIComponent(keyword)}&page=${page}`, TIMEOUT.search)
    const list = (d.list || []).map(_fromSong)
    return { list, allPage: 1, total: d.total || list.length, limit, source: id }
  },
}

// ---------------------------------------------------------------------------
// 播放 / 歌词 / 封面
// ---------------------------------------------------------------------------
const getMusicUrl = (songInfo, type) => {
  return {
    promise: (async() => {
      const sm = songInfo.songmid
      if (!sm) throw new Error('fail')
      const d = await _get(`/xiaoai/play?id=${encodeURIComponent(sm)}`, TIMEOUT.play)
      if (!d.url) throw new Error(d.error || 'fail')
      // 爱听网音频在酷我 CDN 上，需要带 header（主要是 Referer）才能放
      if (d.header && Object.keys(d.header).length) setPlayHeaders(d.url, d.header)
      return { url: d.url, type: type === 'flac' ? 'flac' : '128k', lyric: d.lrc }
    })(),
  }
}

const getLyric = (songInfo) => {
  return {
    promise: (async() => {
      const sm = songInfo.songmid
      if (!sm) throw new Error('fail')
      const d = await _get(`/xiaoai/play?id=${encodeURIComponent(sm)}`, TIMEOUT.play)
      if (!d.lrc || !d.lrc.trim()) throw new Error('fail')
      return { lyric: d.lrc, tlyric: '', rlyric: '', lxlyric: '' }
    })(),
  }
}

const getPic = (songInfo) => Promise.resolve(songInfo.img || '')

// ---------------------------------------------------------------------------
// 歌单/分类浏览：把爱听网精选榜单当作分类，/songs 出歌曲
// 说明：榜单返回的每一项本身就是歌曲（播放载荷），这里缓存元数据，
//       供 getListDetail 在只拿到 songmid 时还原歌名/歌手。
// ---------------------------------------------------------------------------
const _songCache = new Map()

// 卡片类型（歌单/专辑/歌手/MV）在列表层不出歌，点进去才由 /xiaoai/detail 展开
const KIND_LABEL = { playlist: '歌单', album: '专辑', singer: '歌手', mv: 'MV', card: '合集' }
const isCard = (it) => !!it && it.kind && it.kind !== 'song'

const songList = {
  sortList: [{ name: '默认', tid: 'default', id: 'default' }],
  async getTags() {
    try {
      const d = await _get('/xiaoai/boards', 20000)
      const list = (d.list || []).map(it => ({
        parent_id: 'xiaoai',
        parent_name: '爱听网',
        id: it.id,
        name: it.name || '未知榜单',
        source: id,
      }))
      return { tags: [{ name: '爱听网', list }], hotTag: list, source: id }
    } catch (_) {
      return { tags: [], hotTag: [], source: id }
    }
  },
  async getList(sortId = 'default', tagId = '', page = 1) {
    const empty = { list: [], total: 0, page, limit: PAGE_SIZE, maxPage: 1, key: tagId, id: tagId, source: id }
    if (!tagId) {
      const t = await this.getTags()
      tagId = t.hotTag?.[0]?.id || ''
      if (!tagId) return empty
    }
    const d = await _get(`/songs?url=${encodeURIComponent(tagId)}&page=${page}`, 30000)
    const list = (d.list || []).map(it => {
      if (it.id) _songCache.set(it.id, it)
      return {
        id: it.id,
        name: it.name || '',
        author: it.singer || (isCard(it) ? KIND_LABEL[it.kind] || '合集' : ''),
        img: it.pic || '',
        source: id,
        total: isCard(it) ? 0 : 1,
        desc: it.name || '',
      }
    })
    return { list, total: d.total || list.length, page, limit: PAGE_SIZE, maxPage: 1, key: tagId, id: tagId, source: id }
  },
  async getListDetail(listId, page = 1) {
    const it = _songCache.get(listId)
    const pack = (list, info) => ({
      list, total: list.length, page, limit: PAGE_SIZE, maxPage: 1,
      key: listId, id: listId, source: id, info,
    })

    // 1) 单曲（服务端已给播放载荷）
    if (it && !isCard(it)) {
      const s = _fromSong(it)
      return pack([s], { name: it.name || '', img: it.pic || '', desc: '', author: it.singer || '', play_count: '' })
    }

    // 2) 卡片（歌单/专辑/歌手/MV）：向服务端展开成歌曲列表
    //    缓存丢失也能工作——卡片 id 本身就是 22a5 页面 URL
    if (!it || isCard(it)) {
      if (/^https?:\/\//.test(listId)) {
        try {
          const d = await _get(`/xiaoai/detail?url=${encodeURIComponent(listId)}`, 60000)
          const list = (d.list || []).map(_fromSong)
          return pack(list, {
            name: d.name || it?.name || '',
            img: d.pic || it?.pic || '',
            desc: '', author: it?.singer || '', play_count: '',
          })
        } catch (_) {}
      }
    }
    return pack([], { name: it?.name || '', img: it?.pic || '', desc: '', author: it?.singer || '', play_count: '' })
  },
}

const init = () => Promise.resolve()

export default {
  name,
  musicSearch,
  songList,
  leaderboard,
  getMusicUrl,
  getLyric,
  getPic,
  init,
}
