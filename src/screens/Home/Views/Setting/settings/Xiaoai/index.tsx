import { memo, useCallback, useState } from 'react'
import { View, StyleSheet, Alert, Text, Keyboard } from 'react-native'

import InputItem, { type InputItemProps } from '../../components/InputItem'
import Section from '../../components/Section'
import Button from '../../components/Button'
import { useSettingValue } from '@/store/setting/hook'
import { updateSetting } from '@/core/common'
import { httpFetch } from '@/utils/request'
import settingState from '@/store/setting/state'


type XiaoaiKey = 'xiaiai.base'

const updateXiaoaiSetting = (key: XiaoaiKey, value: string) => {
  updateSetting({ [key]: value } as Partial<LX.AppSetting>)
}

const Field = memo(({
  label,
  settingKey,
  placeholder,
}: {
  label: string
  settingKey: XiaoaiKey
  placeholder?: string
}) => {
  const value = useSettingValue(settingKey)

  const onChanged: InputItemProps['onChanged'] = useCallback((text, callback) => {
    callback(text)
    updateXiaoaiSetting(settingKey, text)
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
    // InputItem 是失焦才把输入提交进设置：先收起键盘触发提交，再读配置，
    // 避免用户光标还在输入框里就点测试导致读到空值
    Keyboard.dismiss()
    await new Promise((resolve) => setTimeout(resolve, 150))
    const b = (settingState.setting['xiaiai.base'] ?? '').trim().replace(/\/+$/, '')
    if (!b) {
      Alert.alert('提示', '请先填写服务器地址\n（输入后若提示此信息，请先点击输入框外空白处再测试）')
      return
    }
    setLastDebug(`正在测试 ${b} ...`)
    // 第 1 步：服务可达性
    try {
      const { body, statusCode } = await httpFetch(`${b}/test`, { method: 'GET', timeout: 10000 }).promise
      if (statusCode !== 200 || !body?.ok) {
        setLastDebug(`服务异常：HTTP ${statusCode}\n地址：${b}/test`)
        Alert.alert('连接失败', `服务返回异常 HTTP ${statusCode}`)
        return
      }
    } catch (e) {
      const msg = (e as Error)?.message || String(e)
      setLastDebug(`无法连接服务器：${msg}\n地址：${b}/test\n\n排查：\n1. 用域名时：域名/端口/反代是否正确，HTTPS 证书需有效（自签名证书连不上）\n2. 用内网 IP 时：手机需与飞牛同一 Wi-Fi（流量/5G 连不上）\n3. 服务是否还在运行：NAS 终端执行 bash start.sh\n4. 浏览器访问 ${b}/test 验证`)
      Alert.alert('连接失败', `无法连接服务器\n${msg}`)
      return
    }
    // 第 2 步：真实搜索（验证服务端到源站链路）
    try {
      const { body, statusCode } = await httpFetch(`${b}/search?key=${encodeURIComponent('爱')}&page=1`, { method: 'GET', timeout: 30000 }).promise
      if (statusCode !== 200) {
        const err = body?.error || `HTTP ${statusCode}`
        setLastDebug(`服务正常，但搜索失败：${err}`)
        Alert.alert('部分正常', `服务可达，但搜索失败：${err}`)
        return
      }
      const n = body?.list?.length ?? 0
      setLastDebug(`连接成功：${body?.name ?? '爱听音乐'}\n服务器：${b}\n搜索测试：正常（返回 ${n} 首）`)
      Alert.alert('连接成功', `服务名：${body?.name ?? '爱听音乐'}\n搜索测试正常（返回 ${n} 首）`)
    } catch (e) {
      const msg = (e as Error)?.message || String(e)
      setLastDebug(`服务可达，但搜索请求失败：${msg}\n（首次搜索服务端需连源站并过人机验证，可能较慢，可再试一次）`)
      Alert.alert('部分正常', `服务可达，但搜索失败：${msg}`)
    }
  }, [])

  return (
    <Section title="小爱音乐">
      <View style={styles.container}>
        <Field
          label="服务器地址"
          settingKey="xiaiai.base"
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
