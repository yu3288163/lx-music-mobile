// [二开] 视频播放器 overlay（Alist MP4/MV 等）
// - 自定义控制层：上一曲/播放暂停/下一曲、进度条、时间、全屏（横屏）、画中画、关闭
// - 列表上下曲：当前列表内穿梭，视频直接播；遇到歌曲交回音乐播放器；文件夹自动跳过
// - 后台播放：playInBackground，切后台/息屏声音不断
// - 画中画：原生 VideoTools.enterPip()（API 26+）
// - 全屏：横屏切换，关闭时自动恢复竖屏
import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ActivityIndicator,
  BackHandler,
  TouchableOpacity,
  useWindowDimensions,
  View,
} from 'react-native'
import Video, { type VideoRef } from 'react-native-video'

import Text from '@/components/common/Text'
import Slider from '@/components/common/Slider'
import { createStyle, toast } from '@/utils/tools'
import { enterPip, setVideoOrientation } from '@/utils/nativeModules/videoTools'
import { dismissOverlay } from '../utils'
import type { VideoPlayerProps } from '../videoPlayer'
import musicSdk from '@/utils/musicSdk'
import { toOldMusicInfo } from '@/utils'

// 视频后缀（用于兜底判断条目是否为视频）
const VIDEO_EXT = ['mp4', 'mkv', 'avi', 'mov', 'flv', 'webm', 'm4v', 'ts', 'wmv', 'rmvb', '3gp', 'mpeg', 'mpg', 'm2ts']

// 判断条目是否为视频：优先用 isAlistVideo / isVideo 标记，缺失时按文件名后缀兜底
const isVideoEntry = (it: any): boolean => {
  if (!it) return false
  if (it.isAlistVideo || it.isVideo) return true
  const p = String(it.meta?.songId ?? it.songmid ?? '')
  const i = p.lastIndexOf('.')
  return i > 0 && VIDEO_EXT.includes(p.slice(i + 1).toLowerCase())
}

// 在列表中朝 dir 方向找下一个视频目标：跳过文件夹与音频条目，只在视频之间穿梭
const findTargetIndex = (list: any[], from: number, dir: 1 | -1): number => {
  let i = from + dir
  while (i >= 0 && i < list.length) {
    const it = list[i]
    if (it?.isAlistFolder || !isVideoEntry(it)) {
      i += dir
      continue
    }
    return i
  }
  return -1
}

const HIDE_CONTROLS_DELAY = 3500

// 倍速档位
const RATES = [0.75, 1, 1.25, 1.5, 2]

const formatTime = (sec: number) => {
  if (!isFinite(sec) || sec < 0) return '00:00'
  sec = Math.floor(sec)
  const h = Math.floor(sec / 3600)
  const m = Math.floor((sec % 3600) / 60)
  const s = sec % 60
  const mm = String(m).padStart(2, '0')
  const ss = String(s).padStart(2, '0')
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`
}

export default memo(({
  componentId,
  url: initUrl,
  title: initTitle,
  artist: initArtist,
  list,
  index,
}: VideoPlayerProps & { componentId: string }) => {
  const videoRef = useRef<VideoRef>(null)
  const hideTimerRef = useRef<ReturnType<typeof setTimeout>>()
  const [url, setUrl] = useState(initUrl)
  const [title, setTitle] = useState(initTitle)
  const [artist, setArtist] = useState(initArtist)
  const [paused, setPaused] = useState(false)
  const [currentTime, setCurrentTime] = useState(0)
  const [duration, setDuration] = useState(0)
  const [buffering, setBuffering] = useState(true)
  const [showControls, setShowControls] = useState(true)
  const [landscape, setLandscape] = useState(false)
  const [loading, setLoading] = useState(false)
  const [rateIndex, setRateIndex] = useState(1)
  const rate = RATES[rateIndex]
  const [indexState, setIndexState] = useState(index ?? -1)
  const [dragging, setDragging] = useState(false)
  const { width, height } = useWindowDimensions()

  const hasList = Array.isArray(list) && typeof index === 'number'

  const clearHideTimer = useCallback(() => {
    if (hideTimerRef.current) clearTimeout(hideTimerRef.current)
  }, [])

  const scheduleHide = useCallback(() => {
    clearHideTimer()
    hideTimerRef.current = setTimeout(() => {
      setShowControls(false)
    }, HIDE_CONTROLS_DELAY)
  }, [clearHideTimer])

  const toggleControls = useCallback(() => {
    setShowControls(prev => {
      const next = !prev
      if (next) scheduleHide()
      else clearHideTimer()
      return next
    })
  }, [scheduleHide, clearHideTimer])

  // 关闭：恢复竖屏 + dismiss
  const close = useCallback(() => {
    setVideoOrientation(false)
    void dismissOverlay(componentId)
  }, [componentId])

  // 硬件返回键：横屏先回竖屏，否则关闭播放器
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (landscape) {
        setLandscape(false)
        setVideoOrientation(false)
        return true
      }
      close()
      return true
    })
    return () => sub.remove()
  }, [landscape, close])

  // 卸载兜底：恢复竖屏、清理定时器
  useEffect(() => () => {
    setVideoOrientation(false)
    clearHideTimer()
  }, [clearHideTimer])

  const toggleFullscreen = useCallback(() => {
    setLandscape(prev => {
      setVideoOrientation(!prev)
      return !prev
    })
  }, [])

  const togglePip = useCallback(() => {
    setShowControls(false)
    clearHideTimer()
    enterPip()
  }, [clearHideTimer])

  const togglePlay = useCallback(() => {
    setPaused(prev => !prev)
    scheduleHide()
  }, [scheduleHide])

  // 循环切换倍速
  const cycleRate = useCallback(() => {
    setRateIndex(prev => {
      const next = (prev + 1) % RATES.length
      toast('倍速 ' + RATES[next] + 'x')
      return next
    })
    scheduleHide()
  }, [scheduleHide])

  const handleSeek = useCallback((sec: number) => {
    setCurrentTime(sec)
    videoRef.current?.seek(sec)
    scheduleHide()
  }, [scheduleHide])

  // 上一曲 / 下一曲
  const goTo = useCallback(async(dir: 1 | -1) => {
    if (!hasList) return
    const list2 = list as any[]
    // 以「当前所在位置」为基准继续找，连点下一曲才能一路往下走
    const from = indexState >= 0 ? indexState : (index as number)
    const target = findTargetIndex(list2, from, dir)
    if (target < 0) return
    const item = list2[target]
    // 视频：取直链后在同一播放器切换。
    // [二开] 按条目自身来源取链：Alist 走 musicSdk.alist，TVBox（如爱听音乐 MV）走
    // musicSdk.tvbox（原代码写死 musicSdk.alist，非 Alist 视频会取链失败）。
    const srcSdk = (musicSdk as any)[item.source]
    if (!srcSdk?.getMusicUrl) {
      setLoading(false)
      toast('该来源不支持视频取链')
      return
    }
    setLoading(true)
    try {
      const { promise } = srcSdk.getMusicUrl(toOldMusicInfo(item), '128k')
      const { url: u } = await promise
      if (!u) {
        setLoading(false)
        toast('无法获取视频直链')
        return
      }
      setUrl(u)
      setTitle(item.name)
      setArtist(item.singer || undefined)
      setIndexState(target)
      setCurrentTime(0)
      setDuration(0)
      setBuffering(true)
      setPaused(false)
    } catch (err) {
      setLoading(false)
      toast('切换失败：' + ((err as any)?.message || err))
      return
    }
    setLoading(false)
    setShowControls(true)
    scheduleHide()
  }, [hasList, list, index, indexState, scheduleHide])

  const prevDisabled = !hasList || findTargetIndex(list as any[], indexState >= 0 ? indexState : (index as number), -1) < 0
  const nextDisabled = !hasList || findTargetIndex(list as any[], indexState >= 0 ? indexState : (index as number), 1) < 0

  // 屏幕旋转后重置自动隐藏
  useEffect(() => {
    if (showControls) scheduleHide()
  }, [width, height, showControls, scheduleHide])

  // 初始显示若干秒后隐藏
  useEffect(() => {
    scheduleHide()
    return clearHideTimer
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const progress = duration > 0 ? currentTime / duration : 0
  const isLandscape = width > height
  // 竖屏：视频按 16:9 高度自适应；横屏：铺满
  const videoAreaStyle = isLandscape
    ? styles.videoFill
    : { ...styles.videoPortrait, height: Math.round(width * 9 / 16) }

  // source 必须是稳定引用：内联对象每次渲染都新建，会导致 react-native-video 反复重载
  const videoSource = useMemo(() => ({ uri: url } as any), [url])

  return (
    <View style={styles.root}>
      <View style={[styles.videoWrap, videoAreaStyle]}>
        <Video
          ref={videoRef}
          source={videoSource}
          style={styles.video}
          resizeMode="contain"
          paused={paused}
          rate={rate}
          playInBackground={true}
          preventsDisplaySleepDuringVideoPlayback={true}
          progressUpdateInterval={500}
          onLoad={(data) => {
            setDuration(data?.duration ?? 0)
            setBuffering(false)
          }}
          onProgress={(data) => {
            // 拖动进度条时不要被播放进度覆盖
            if (!dragging) setCurrentTime(data?.currentTime ?? 0)
          }}
          onBuffer={(data) => setBuffering(!!data?.isBuffering)}
          onError={(data) => {
            setBuffering(false)
            setLoading(false)
            setPaused(true)
            setShowControls(true)
            const msg = (data as any)?.error?.errorString || (data as any)?.error?.code
            toast('视频加载失败' + (msg ? '：' + msg : ''))
          }}
          onEnd={() => {
            // 自动下一曲；已是最后一个视频则停在结尾
            setPaused(true)
            setShowControls(true)
            clearHideTimer()
            const from = indexState >= 0 ? indexState : (index as number)
            if (hasList && findTargetIndex(list as any[], from, 1) >= 0) void goTo(1)
          }}
        />
        {/* 独立触摸层：Video 是原生视图，包在 TouchableOpacity 里可能收不到点击 */}
        <TouchableOpacity
          style={styles.touchLayer}
          activeOpacity={1}
          onPress={toggleControls}
        />
        {/* 中部：上一曲 / 播放暂停 / 下一曲（居中于视频区，非整个屏幕） */}
        {showControls && (
          <View style={styles.centerRow} pointerEvents="box-none">
            <TouchableOpacity
              style={[styles.iconBtn, prevDisabled && styles.disabled]}
              onPress={() => !prevDisabled && goTo(-1)}
              disabled={prevDisabled}
              hitSlop={styles.hitSlop}
            >
              <Text style={styles.iconText}>{'⏮'}</Text>
            </TouchableOpacity>
            <TouchableOpacity style={styles.centerBtn} onPress={togglePlay} hitSlop={styles.hitSlop}>
              <Text style={styles.playIcon}>{paused ? '▶' : '⏸'}</Text>
            </TouchableOpacity>
            <TouchableOpacity
              style={[styles.iconBtn, nextDisabled && styles.disabled]}
              onPress={() => !nextDisabled && goTo(1)}
              disabled={nextDisabled}
              hitSlop={styles.hitSlop}
            >
              <Text style={styles.iconText}>{'⏭'}</Text>
            </TouchableOpacity>
          </View>
        )}
        {(buffering || loading) && (
          <View style={styles.buffering} pointerEvents="none">
            <ActivityIndicator size="large" color="#ffffff" />
          </View>
        )}
      </View>

      {showControls && (
        <>
          {/* 顶部：返回 + 标题 + 画中画 */}
          <View style={styles.topBar}>
            <TouchableOpacity style={styles.iconBtn} onPress={close} hitSlop={styles.hitSlop}>
              <Text style={styles.iconText}>{'✕'}</Text>
            </TouchableOpacity>
            <View style={styles.titleWrap}>
              <Text numberOfLines={1} style={styles.title}>{title}</Text>
              {artist ? <Text numberOfLines={1} style={styles.artist}>{artist}</Text> : null}
            </View>
            <TouchableOpacity style={styles.iconBtn} onPress={togglePip} hitSlop={styles.hitSlop}>
              <Text style={styles.iconText}>{'⧉'}</Text>
            </TouchableOpacity>
          </View>

          {/* 底部：进度 + 时间 + 倍速 + 全屏（竖屏在视频下方，横屏浮在视频上） */}
          <View style={[styles.bottomBar, isLandscape ? styles.bottomBarOverlay : styles.bottomBarFlow]}>
            <Text style={styles.timeText}>{formatTime(currentTime)}</Text>
            <View style={styles.sliderWrap}>
              <Slider
                value={progress}
                minimumValue={0}
                maximumValue={1}
                onSlidingStart={() => {
                  setDragging(true)
                  clearHideTimer()
                }}
                onValueChange={(v: number) => {
                  // 拖动过程中实时更新左侧时间显示
                  if (duration > 0) setCurrentTime(v * duration)
                }}
                onSlidingComplete={(v: number) => {
                  setDragging(false)
                  if (duration > 0) handleSeek(v * duration)
                  else scheduleHide()
                }}
              />
            </View>
            <Text style={styles.timeText}>{formatTime(duration)}</Text>
            <TouchableOpacity style={styles.rateBtn} onPress={cycleRate} hitSlop={styles.hitSlop}>
              <Text style={styles.rateText}>{rate}x</Text>
            </TouchableOpacity>
            <TouchableOpacity style={styles.iconBtn} onPress={toggleFullscreen} hitSlop={styles.hitSlop}>
              <Text style={styles.iconText}>{landscape ? '⤡' : '⤢'}</Text>
            </TouchableOpacity>
          </View>
        </>
      )}
    </View>
  )
})

const styles = createStyle({
  root: {
    flex: 1,
    backgroundColor: '#000000',
    justifyContent: 'center',
    alignItems: 'center',
  },
  videoWrap: {
    alignSelf: 'center',
    width: '100%',
    backgroundColor: '#000000',
    justifyContent: 'center',
  },
  videoFill: {
    flex: 1,
  },
  videoPortrait: {
    width: '100%',
  },
  video: {
    width: '100%',
    height: '100%',
  },
  touchLayer: {
    position: 'absolute',
    left: 0,
    right: 0,
    top: 0,
    bottom: 0,
  },
  buffering: {
    position: 'absolute',
    left: 0,
    right: 0,
    top: 0,
    bottom: 0,
    alignItems: 'center',
    justifyContent: 'center',
  },
  topBar: {
    position: 'absolute',
    left: 0,
    right: 0,
    top: 0,
    height: 56,
    paddingHorizontal: 8,
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: 'rgba(0,0,0,0.35)',
  },
  titleWrap: {
    flex: 1,
    marginHorizontal: 8,
  },
  title: {
    color: '#ffffff',
    fontSize: 15,
  },
  artist: {
    color: 'rgba(255,255,255,0.7)',
    fontSize: 12,
    marginTop: 2,
  },
  centerRow: {
    position: 'absolute',
    alignSelf: 'center',
    left: 0,
    right: 0,
    top: '50%',
    marginTop: -28,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
  },
  centerBtn: {
    width: 64,
    height: 56,
    alignItems: 'center',
    justifyContent: 'center',
  },
  playIcon: {
    color: '#ffffff',
    fontSize: 36,
  },
  bottomBar: {
    paddingHorizontal: 12,
    paddingVertical: 6,
    flexDirection: 'row',
    alignItems: 'center',
  },
  // 横屏：控制条浮在视频底部
  bottomBarOverlay: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    backgroundColor: 'rgba(0,0,0,0.35)',
  },
  // 竖屏：控制条紧跟视频下方（root 为 column 居中）
  bottomBarFlow: {
    width: '100%',
    backgroundColor: 'rgba(0,0,0,0.55)',
  },
  sliderWrap: {
    flex: 1,
    marginHorizontal: 8,
  },
  timeText: {
    color: 'rgba(255,255,255,0.9)',
    fontSize: 12,
    minWidth: 42,
    textAlign: 'center',
  },
  rateBtn: {
    paddingHorizontal: 8,
    height: 40,
    alignItems: 'center',
    justifyContent: 'center',
  },
  rateText: {
    color: '#ffffff',
    fontSize: 13,
    fontWeight: 'bold',
  },
  iconBtn: {
    width: 44,
    height: 40,
    alignItems: 'center',
    justifyContent: 'center',
  },
  iconText: {
    color: '#ffffff',
    fontSize: 22,
  },
  disabled: {
    opacity: 0.3,
  },
  hitSlop: {
    top: 10,
    bottom: 10,
    left: 10,
    right: 10,
  },
})
