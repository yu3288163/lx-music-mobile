import { NativeModules } from 'react-native'

// [二开] 视频播放辅助原生模块：画中画 + 横竖屏
const { VideoTools } = NativeModules as {
  VideoTools: {
    enterPip: () => void
    setOrientation: (landscape: boolean) => void
  }
}

/** 进入画中画模式（API 26+，低版本静默忽略） */
export const enterPip = (): void => {
  try {
    VideoTools?.enterPip()
  } catch { /* ignore */ }
}

/** 切换横竖屏；landscape=true 横屏 */
export const setVideoOrientation = (landscape: boolean): void => {
  try {
    VideoTools?.setOrientation(landscape)
  } catch { /* ignore */ }
}
