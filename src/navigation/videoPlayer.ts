// [二开] 全局视频播放器（Alist 视频 / MV 等）
// 用法：showVideoPlayer({ url, title, artist }) —— 任意页面可拉起；
// 播放器为 RNN overlay（单 Activity 之上），关闭时自动恢复竖屏。
import { Navigation } from 'react-native-navigation'
import themeState from '@/store/theme/state'
import { getStatusBarStyle } from './utils'
import { VIDEO_PLAYER_MODAL } from './screenNames'

export interface VideoPlayerProps {
  url: string
  title: string
  artist?: string
  /** 当前所在列表（用于上一曲/下一曲；不传则禁用上下曲） */
  list?: any[]
  /** 当前在列表中的索引 */
  index?: number
}

export const showVideoPlayer = ({ url, title, artist, list, index }: VideoPlayerProps) => {
  const theme = themeState.theme

  void Navigation.showOverlay({
    component: {
      name: VIDEO_PLAYER_MODAL,
      passProps: { url, title, artist, list, index },
      options: {
        layout: {
          componentBackgroundColor: '#000000',
        },
        overlay: {
          interceptTouchOutside: true,
        },
        statusBar: {
          drawBehind: true,
          visible: false,
          style: getStatusBarStyle(theme.isDark),
          backgroundColor: 'transparent',
        },
        navigationBar: {
          backgroundColor: '#000000',
        },
      },
    },
  })
}
