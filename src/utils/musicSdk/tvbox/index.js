// [二开] TVBox音乐（单一入口，服务器上多个 py 源）
//
// 服务器（server/ 目录，部署在飞牛 NAS）把 DrPY 格式的 py 源以 HTTP API 暴露：
//   GET /sources            源列表
//   GET /tags               所有源的分类（按源分组）
//   GET /category?src&tid&pg   某源某分类的内容
//   GET /detail?src&ids         详情（vod_play_url 拆成歌曲）
//   GET /search?key&pg&limit   跨所有源聚合搜索
//   GET /play?src&flag&id      取播放地址（附 header/歌词）
//
// App 只在设置里填一个服务器地址；新增/更新 py 源只动服务器，本文件不用改。
//
// songmid 约定：`tvbox~<源key>~<base64url(JSON{flag,id})>`

import { httpFetch } from '../../request'
import { getBase } from './config'
import { setPlayHeaders } from '../py/playHeaders'
import { b64urlDecode, b64urlEncode, makeMusicInfo } from '../py/util'
import leaderboard from './leaderboard'

const id = 'tvbox'
const name = 'TVBox音乐'
const PAGE_SIZE = 30

const TIMEOUT = { search: 30000, list: 20000, play: 30000 }

const _get = async(path, timeout = 20000) => {
  const base = getBase()
  if (!base) throw new Error('未配置 TVBox 服务器地址（设置 → TVBox音乐）')
  const { body, statusCode } = await httpFetch(`${base}${path}`, { method: 'GET', timeout }).promise
  if (statusCode !== 200) throw new Error(body?.error || `服务器返回 HTTP ${statusCode}`)
  return body || {}
}

// ---------------------------------------------------------------------------
// songmid 编解码：flag 可能带中文、id 可能是一整条 URL/base64，必须编码后传输
// ---------------------------------------------------------------------------
const _encode = (src, flag, sid) => `${id}~${src}~${b64urlEncode(JSON.stringify({ f: flag || '', i: sid || '' }))}`
const _decode = (songmid) => {
  const raw = songmid.slice(songmid.indexOf('~') + 1)
  const sep = raw.indexOf('~')
  if (sep < 0) return null
  try {
    const obj = JSON.parse(b64urlDecode(raw.slice(sep + 1)))
    return { s: raw.slice(0, sep), f: obj.f || '', i: obj.i || '' }
  } catch {
    return null
  }
}

// 列表卡片 id 编码：`tvbox~<源key>~<base64url(vod_id)>`
const _encodeCard = (src, vodId) => `${id}~${src}~${b64urlEncode(vodId)}`
const _decodeCard = (listId) => {
  const raw = listId.slice(listId.indexOf('~') + 1)
  const sep = raw.indexOf('~')
  if (sep < 0) return null
  try {
    return { s: raw.slice(0, sep), v: b64urlDecode(raw.slice(sep + 1)) }
  } catch {
    return null
  }
}

const _singerWith = (singer, srcName) => {
  const s = (singer || '').trim()
  const n = (srcName || '').trim()
  if (s && n) return `${s} · ${n}`
  return s || n
}

// ---------------------------------------------------------------------------
// 搜索（服务器跨所有 py 源聚合，已按源轮转合并，不会前几个源占满整页）
// ---------------------------------------------------------------------------
const musicSearch = {
  limit: PAGE_SIZE,
  async search(str, page = 1, limit = PAGE_SIZE) {
    const keyword = String(str || '').trim()
    if (!keyword) return { list: [], allPage: 1, total: 0, limit, source: id }
    const d = await _get(`/search?key=${encodeURIComponent(keyword)}&pg=${page}&limit=${limit}`, TIMEOUT.search)
    const list = (d.list || []).map(it => {
      // 卡片条目（无播放地址，如酷我搜索返的歌手卡）：TVBox 里点击进详情页。
      // songmid 用卡片编码（/play 无法消费），真正跳转信息放 tvboxCard 字段，
      // 搜索页点击时检测该字段 → pushSonglistDetailScreen（与点歌单卡片同链路）
      if (it.card) {
        const cardId = _encodeCard(it.src, it.id)
        return {
          ...makeMusicInfo(id, {
            name: it.name || '',
            singer: _singerWith(it.singer, it.srcName),
            songmid: cardId,
            albumName: it.srcName || '',
            img: it.pic || '',
          }),
          tvboxCard: cardId,
        }
      }
      return makeMusicInfo(id, {
        name: it.name || '',
        singer: _singerWith(it.singer, it.srcName),
        songmid: _encode(it.src, it.flag, it.id),
        albumName: it.srcName || '',
        img: it.pic || '',
        isVideo: it.flag === 'MV',
      })
    })
    return { list, allPage: d.allPage || 1, total: d.total || list.length, limit, source: id }
  },
}

// ---------------------------------------------------------------------------
// 歌单页：标签 = 服务器所有源的 TVBox 分类（按源分组）；
//         卡片 = 某源某分类的内容；详情 = vod_play_url 拆出的歌曲
// ---------------------------------------------------------------------------
const songList = {
  sortList: [{ name: '默认', tid: 'default', id: 'default' }],
  async getTags() {
    const d = await _get('/tags')
    const tags = d.tags || []
    return { tags, hotTag: tags.length ? tags[0].list : [], source: id }
  },
  async getList(sortId = 'default', tagId = '', page = 1) {
    let realTag = tagId
    // 未选分类时（如刚切到 TVBox音乐，Content.tsx 会把 tagId 清空）：
    // 其他源此时拉默认推荐，tvbox 没有"默认榜"，自动取第一个源的第一个分类兜底
    if (!/^[^~]+~.+$/.test(realTag)) {
      const t = await _get('/tags')
      realTag = (t.tags || [])[0]?.list?.[0]?.id || ''
      if (!realTag) return { list: [], total: 0, page, limit: PAGE_SIZE, maxPage: 1, key: tagId, id: tagId, source: id }
    }
    const m = /^([^~]+)~(.*)$/.exec(realTag)
    if (!m) return { list: [], total: 0, page, limit: PAGE_SIZE, maxPage: 1, key: tagId, id: tagId, source: id }
    const d = await _get(`/category?src=${encodeURIComponent(m[1])}&tid=${encodeURIComponent(m[2])}&pg=${page}`)
    // 网关报错（源不存在/上游异常）不能静默吞成空白页，抛出去让列表显示错误态可重试
    if (d.error) throw new Error(d.error)
    const list = (d.list || []).map(v => ({
      id: _encodeCard(m[1], v.vod_id),
      name: v.vod_name || '',
      author: v.vod_remarks || '',
      source: id,
      total: 0,
      desc: v.vod_name || '',
      img: v.vod_pic || '',
    }))
    return {
      list, total: d.total ?? list.length, page: d.page || page, limit: d.limit || PAGE_SIZE,
      maxPage: d.pagecount || 1, key: tagId, id: tagId, source: id,
    }
  },
  async getListDetail(listId, page = 1) {
    const p = _decodeCard(listId)
    if (!p) return { list: [], total: 0, page, limit: PAGE_SIZE, maxPage: 1, key: listId, id: listId, source: id, info: { name: '' } }
    const d = await _get(`/detail?src=${encodeURIComponent(p.s)}&ids=${encodeURIComponent(p.v)}`)
    if (d.error) throw new Error(d.error)
    const v = (d.list || [])[0] || {}
    const list = (v.songs || []).map(s => makeMusicInfo(id, {
      name: s.name || '',
      singer: '',
      songmid: _encode(p.s, s.flag, s.id),
      albumName: v.vod_name || '',
      img: v.vod_pic || '',
      // [二开] MV 条目（flag 来自 py 的 vod_play_from="MV"）标记 isVideo，
      // UI 层据此走内置视频播放器，而非洛雪音频播放器
      isVideo: s.flag === 'MV',
    }))
    return {
      list, total: list.length, page, limit: PAGE_SIZE, maxPage: 1,
      key: listId, id: listId, source: id, info: { name: v.vod_name || '', img: v.vod_pic || '' },
    }
  },
}

// ---------------------------------------------------------------------------
// 播放 / 歌词 / 封面
// ---------------------------------------------------------------------------
const getMusicUrl = (songInfo, type) => {
  return {
    promise: (async() => {
      const p = _decode(songInfo.songmid)
      if (!p) throw new Error('fail')
      const d = await _get(
        `/play?src=${encodeURIComponent(p.s)}&flag=${encodeURIComponent(p.f)}&id=${encodeURIComponent(p.i)}`,
        TIMEOUT.play,
      )
      if (!d.url) throw new Error(d.error || 'fail')
      // py 源 playerContent 返回的 header（酷我/DJ 的 Referer）必须挂到播放器请求上
      if (d.header && Object.keys(d.header).length) setPlayHeaders(d.url, d.header)
      return { url: d.url, type: type === 'flac' ? 'flac' : '128k' }
    })(),
  }
}

const getLyric = (songInfo) => {
  return {
    promise: (async() => {
      const p = _decode(songInfo.songmid)
      if (!p) throw new Error('fail')
      const d = await _get(
        `/play?src=${encodeURIComponent(p.s)}&flag=${encodeURIComponent(p.f)}&id=${encodeURIComponent(p.i)}`,
        TIMEOUT.play,
      )
      if (!d.lyric || !d.lyric.trim()) throw new Error('fail')
      return { lyric: d.lyric, tlyric: '', rlyric: '', lxlyric: '' }
    })(),
  }
}

const getPic = (songInfo) => Promise.resolve(songInfo.img || '')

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
