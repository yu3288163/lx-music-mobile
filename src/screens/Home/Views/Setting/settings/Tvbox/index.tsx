import { memo, useCallback, useState } from 'react'
import { View, StyleSheet, Alert, Text, Keyboard } from 'react-native'

import InputItem, { type InputItemProps } from '../../components/InputItem'
import Section from '../../components/Section'
import Button from '../../components/Button'
import { useSettingValue } from '@/store/setting/hook'
import { updateSetting } from '@/core/common'
import { httpFetch } from '@/utils/request'
import settingState from '@/store/setting/state'
import { normalizeBase } from '@/utils/musicSdk/tvbox/config'


type TvboxKey = 'tvbox.base'

const updateTvboxSetting = (key: TvboxKey, value: string) => {
  updateSetting({ [key]: value } as Partial<LX.AppSetting>)
}

const Field = memo(({
  label,
  settingKey,
  placeholder,
}: {
  label: string
  settingKey: TvboxKey
  placeholder?: string
}) => {
  const value = useSettingValue(settingKey)

  const onChanged: InputItemProps['onChanged'] = useCallback((text, callback) => {
    // 边输边修掉最常见的两种填法错误：末尾带斜杠、把接口路径 /sources 当成地址
    const cleaned = text.trim().replace(/\/+$/, '').replace(/\/+(sources|health)$/i, '')
    callback(cleaned)
    updateTvboxSetting(settingKey, cleaned)
  }, [settingKey])

  return (
    <InputItem
      value={value}
      label={label}
      placeholder={placeholder}
      onChanged={onChanged}
      autoCapitalize="none"
      autoCorrect={false}
    />
  )
})

export default memo(() => {
  const [lastDebug, setLastDebug] = useState('')

  const handleTest = useCallback(async() => {
    // InputItem 失焦才提交：先收键盘，避免读到空值
    Keyboard.dismiss()
    await new Promise((resolve) => setTimeout(resolve, 150))
    const b = normalizeBase(settingState.setting['tvbox.base'] ?? '')
    if (!b) {
      Alert.alert('提示', '请先填写服务器地址\n（输入后若提示此信息，请先点击输入框外空白处再测试）')
      return
    }
    setLastDebug(`正在测试 ${b} ...`)
    // 第 1 步：服务可达性 + 源列表
    let names = ''
    try {
      const { body: raw, statusCode } = await httpFetch(`${b}/sources`, { method: 'GET', timeout: 10000 }).promise
      const body = raw as { list?: Array<{ name: string }> } | null
      if (statusCode !== 200 || !Array.isArray(body?.list)) {
        setLastDebug(`服务异常：HTTP ${statusCode}\n地址：${b}/sources`)
        Alert.alert('连接失败', `服务返回异常 HTTP ${statusCode}`)
        return
      }
      names = (body.list || []).map((x: { name: string }) => x.name).join('、')
      setLastDebug(`服务器已连接，加载了 ${body.list.length} 个源：\n${names}`)
    } catch (e) {
      const msg = (e as Error)?.message || String(e)
      setLastDebug(`无法连接服务器：${msg}\n地址：${b}\n\n排查：\n1. 手机需与飞牛 NAS 同一 Wi-Fi（内网 IP 才行，5G/流量连不上）\n2. NAS 上网关是否在跑：Docker 部署则 docker ps 看 xiaoai-music 容器；直跑则 ps aux | grep server.py\n3. 浏览器访问 ${b}/health 验证（应返回 ok:true）\n4. 地址只填到端口：http://IP或域名:8899（不要带 /sources，App 会自己拼）\n5. 网关与旧小爱服务器共用同一个容器，端口仍是 8899；换 py 源后执行 curl -X POST ${b}/reload 即可生效`)
      Alert.alert('连接失败', `无法连接服务器\n${msg}`)
      return
    }
    // 第 2 步：跨源聚合搜索（验证服务端到各 py 源的链路）
    try {
      const { body: raw2, statusCode } = await httpFetch(
        `${b}/search?key=${encodeURIComponent('晴天')}&pg=1&limit=10`,
        { method: 'GET', timeout: 40000 },
      ).promise
      const body = raw2 as { list?: unknown[]; error?: string } | null
      if (statusCode !== 200) {
        setLastDebug(`服务器已连接，但搜索失败：${body?.error || `HTTP ${statusCode}`}`)
        Alert.alert('部分正常', `源列表正常，但搜索失败`)
        return
      }
      const n = body?.list?.length ?? 0
      setLastDebug(`连接成功\n服务器：${b}\n源（${names}）\n跨源搜索「晴天」：${n} 条`)
      Alert.alert('连接成功', `加载 ${names.split('、').length} 个源；搜索测试正常（${n} 条）`)
    } catch (e) {
      const msg = (e as Error)?.message || String(e)
      setLastDebug(`服务器已连接，但搜索请求失败：${msg}\n（首次搜索需连各源站，爱听源要过人机验证，可能较慢，可再试一次）`)
      Alert.alert('部分正常', `源列表正常，但搜索失败：${msg}`)
    }
  }, [])

  return (
    <Section title="TVBox音乐">
      <View style={styles.container}>
        <Text style={styles.desc}>
          填一个服务器地址，服务器上所有的 py 音乐源都会出现在搜索页 / 歌单页的源切换器里。
          服务器部署方法见 docs/tvbox源服务器部署.md；py 源更新只需换服务器上的文件，不用改 App。
        </Text>
        <Field
          label="服务器地址"
          settingKey="tvbox.base"
          placeholder="http://IP或域名:8899"
        />
        <View style={styles.btnRow}>
          <Button onPress={handleTest}>连接测试</Button>
        </View>
        {lastDebug ? (
          <View style={styles.debugBox}>
            <Text style={styles.debugText} selectable>{lastDebug}</Text>
          </View>
        ) : null}
      </View>
    </Section>
  )
})

const styles = StyleSheet.create({
  container: {
    paddingTop: 10,
  },
  desc: {
    fontSize: 11,
    lineHeight: 17,
    paddingBottom: 10,
    color: '#666',
  },
  btnRow: {
    flexDirection: 'row',
    marginTop: 15,
    flexWrap: 'wrap',
  },
  debugBox: {
    marginTop: 15,
    padding: 10,
    backgroundColor: 'rgba(0,0,0,0.05)',
    borderRadius: 6,
  },
  debugText: {
    fontSize: 11,
    fontFamily: 'monospace',
    color: '#333',
  },
})
