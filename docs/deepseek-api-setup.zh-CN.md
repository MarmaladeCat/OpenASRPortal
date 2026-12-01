# DeepSeek 语音识别接入

[English](deepseek-api-setup.md) | **简体中文**

OpenASRPortal 使用 API Key 访问 DeepSeek 官方 **Speech to Text（语音识别）**接口。Input 通过 Portal 公共 v1 协议使用该档案。

## 获取与配置 Key

1. 登录 [DeepSeek 开放平台](https://platform.deepseek.com/)，创建 API Key，确认账号已具备语音识别接口权限和足够余额。
2. 打开 Portal `/admin` 并登录，选择 **上游 ASR → 增加上游服务接入 → DeepSeek · 语音识别**。
3. 填写配置 ID、名称及 DeepSeek Key。地址固定为 `https://api.deepseek.com/v1/tools/asr`，无需填写模型或语种。
4. 如需代理，先配置 Portal 的 HTTP/HTTPS 全局代理，再打开该档案的 **使用全局 Proxy 代理**；否则直接连接。
5. 保存并测试。连接测试会提交合成静音，可能产生少量费用，只验证访问能力，不代表真实语音识别质量。
6. 将该档案设为默认，或在 Input 中显式选择。Input 的 Portal 卡填写 **Portal 派生的客户端识别 Key**，不是 DeepSeek Key；联合安装可沿用已有 Portal 连接。

修改时 Key 留空即保留本档案已保存的 Key。客户端接口不会返回上游 Key。

## 录音行为与限制

官方接口不是流式识别：Portal 在有界内存中缓存录音，收到 `audio.end` 后仅提交一次。请求使用 `multipart/form-data`，只有 `file` 字段，通过 `Authorization: Bearer <key>` 鉴权；读取 JSON 响应中的 `request_id`、`text`、`duration_ms`。

- 官方接受 PCM16 WAV 或 Ogg Opus，单次最多 **120 秒 / 8 MiB**。Portal 固定发送单声道 16 kHz PCM16 WAV，120 秒加 WAV 头也低于 8 MiB。
- Input 协商 **120 秒**上限，包含 ready 前采集和停止时的尾部音频，到达上限自动停止；等待定稿后再按快捷键开始下一轮。
- 录音中不预览文字，不按本地静音切段，不自动重试或重放音频；停止后返回完整文字并只提交一次。
- 服务自动识别语种，包括普通话、粤语和英语。接口没有语言、模型、提示词或会话热词参数；个人词表仍保留，但不发送给此提供商。
- 空录音在本地结束，不发送请求。提交前取消会丢弃缓存；提交后取消停止等待，但不能保证云端退款。

Portal 沿用 75 秒上传预算，另设 120 秒识别预算。这些应用超时独立于 DeepSeek 官方十分钟的上传限制。完整录音缓存配额在上传完成或清理时释放。

## 配额与错误

使用 **时长额度**，不使用 token 额度。Portal 按接收的源音频样本计量；DeepSeek 按音频时长向上取整到秒计费。Portal 本地额度不等于 DeepSeek 账户余额，用量统计不会自动对齐供应商的取整账单。价格以官方当前说明为准。

- **401 / 403**：检查 DeepSeek Key 和接口权限。
- **402**：检查账户余额。
- **400 / 413**：音频或请求格式无效，或文件过大。
- **408 / 504**：上传或识别超时。
- **429 / 503**：账号并发限制或服务繁忙，稍后重新录音。

上游错误响应正文不会直接展示；失败的录音不会自动再次提交。

## 参考与实现

- [官方语音识别指南](https://api-docs.deepseek.com/zh-cn/guides/asr/)
- [官方 API 文档](https://api-docs.deepseek.com/zh-cn/api/asr/)
- [DeepSeek 开源云端语音识别提供方](https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/experimental/speech-to-text-deepseek)
- [DeepSeek 语音输入架构](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/voice-input.md)

Portal 适配遵循官方 multipart/API Key 协议，参考开源提供方的完整录音生命周期；实现 API Key 访问，不包含 DeepSeek 账号登录。模拟协议和界面测试不能证明真实云端识别质量；需使用公开语音及临时 Key 单独验收。
