// 小爱音乐 服务器配置 —— 仿 alist/config.js
// 服务器地址在 App「设置 → 小爱音乐」里手动填写，代码内不写死，
// 改地址无需重新打包：用户随时可在设置里改成新端口/新 IP。

import settingState from '@/store/setting/state'

export const getXiaoaiConfig = () => {
  const raw = settingState.setting
  const base = (raw['xiaiai.base'] ?? '').replace(/\/+$/, '')
  return { base }
}
