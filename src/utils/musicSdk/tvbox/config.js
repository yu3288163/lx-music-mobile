// [二开] TVBox音乐源 —— 服务器地址读取与容错规范化
// 地址在 App「设置 → TVBox音乐」里填写，代码内不写死：
// 填一个地址即可，服务器上所有 py 源都会出现在搜索/歌单页里。

import settingState from '@/store/setting/state'

/**
 * 把用户填的地址修整成可用的 base：
 * - 去首尾空白、去末尾斜杠
 * - 误填的接口路径（/sources、/health）去掉——App 会自己拼
 * - 少填协议时补 http://
 * @param {string} v 用户输入
 * @returns {string} 规范化后的 base（可能为空串）
 */
const normalizeBase = (v) => {
  let s = (v ?? '').trim().replace(/\/+$/, '')
  s = s.replace(/\/+(sources|health)$/i, '')
  if (s && !/^https?:\/\//i.test(s)) s = 'http://' + s
  return s
}

export const getBase = () => {
  const raw = settingState.setting
  return normalizeBase(raw['tvbox.base'] ?? '')
}

export { normalizeBase }
