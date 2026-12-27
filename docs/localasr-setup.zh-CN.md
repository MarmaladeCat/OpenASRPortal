# 将 OpenLocalASR 接入 Portal

[English](localasr-setup.md) | **简体中文**

适用于 Portal 1.14.0 与 [OpenLocalASR 1.1.0](https://github.com/MarmaladeCat/OpenASRLocal/releases)。LocalASR 在无桌面服务器运行模型，并提供自己的 `/admin` 管理页。可选自包含环境与模型准备见 [LocalASR 使用手册](https://github.com/MarmaladeCat/OpenASRLocal/blob/main/docs/user-guide.zh-CN.md)。

## 准备识别服务

1. 选择匹配 CPU 的 Linux/Windows 包或 Linux Docker 部署。软件包不包含模型权重；将所需模型下载到服务启动时使用的同一模型目录。
2. 在 LocalASR `/admin` → **下游管理** 为 Portal 创建识别 Key，显示时立即复制。它与 Portal 客户端 ASR Key 是不同的凭据。
3. 在 LocalASR `/admin` 准备并启用部署，等待 ready。Portal 跟随当前启用模型，共享模式也不从部署中选择模型。鉴权 `/v1/service` 报告当前模型、服务类型及就绪状态；仅健康可达不代表推理就绪。

## 填写 Portal 卡片

打开 `/admin` → **上游 ASR 接入 → 增加服务接入**；修改已有卡片时先点 **编辑**。

| 字段 | 首次填写 |
| --- | --- |
| 配置 ID / 名称 | 例如 `local-main` / “本地识别” |
| 提供商 | OpenLocalASR |
| WebSocket 地址 | 同机且非容器服务：`ws://127.0.0.1:10095/api-ws/v1/inference` |
| 上游 API Key | LocalASR 签发的识别 Key |
| 使用代理 | 本机/局域网接入通常关闭 |

此地址由 Portal 访问，不是浏览器访问。两个容器应使用共同网络中的服务名，例如实际服务名为 `localasr` 时可用 `ws://localasr:10095/api-ws/v1/inference`。容器内回环地址指容器自身。远程 TLS 部署使用证书有效的 `wss://` 地址，路径保持一致。

点击 **测试上游连接**，测试使用当前表单/代理选择，结果显示在卡片内。成功不代表保存：点击 **保存**、保持 **启用**，再设为默认或从客户端选择。**取消**放弃修改。确需代理时先配置并测试全局 HTTP/HTTPS 代理，已开启但不可用时不会回退直连。

## 验证识别与排查

**查询当前模型与服务**是独立的只读操作，显示当前模型、部署、就绪状态、原生流式/离线分段类型，
以及可用的实时上传/完整文件服务。不发送音频，也不扣 ASR 配额。没有模型输入框或选择器。
请在 LocalASR 切换模型，下一轮录音自动发现。旧 model 字段读取时忽略、保存时移除，保留 Key、地址和配额。

需要明确的完整录音路径时，选择 **OpenLocalASR · 完整录音文件**（`openlocalasr_file`），地址为 `http://127.0.0.1:10095/api/v1/services/aigc/multimodal-generation/generation`，或实际远端 HTTPS 接口。沿用当前模型和服务 Key。Portal 内存缓存整轮，停止后仅提交一次 16 kHz WAV，无预览，每轮限 60 秒；客户端必须协商 `effectiveSessionLimits`。既有 `openlocalasr` WS 配置独立保留，预览时机取决于模型，不能从 WebSocket 推断。

客户端填写 Portal 的 HTTP(S) 地址和 Portal 派生的 ASR Key。使用支持中英文的模型分别录制短句，停止后等待定稿。页面语言下拉框不是模型语言设置；此适配器没有语言列表字段，识别语种和预览能力取决于所选 LocalASR 模型。

- 连接拒绝/超时：检查服务监听地址、发布端口、容器网络及后端路由。
- 未授权：上游填写 LocalASR 服务 Key，不是 Portal 管理密码或客户端 ASR Key。
- 模型未就绪：检查 LocalASR 的 `/v1/service`、权重及 loading/error 状态。
- 缺少发现接口：升级到提供 `/v1/service` 的 LocalASR 构建；Portal 不猜测模型名。
- 启动/录音期间模型切换：重新开始录音；版本校验防止悄然换模型，不自动重放音频。
- 健康正常但识别失败：检查依赖并测试真实音频；健康只是存活检查。不提供 Token 计量，使用时长额度。

Portal 在文件/WS 的 HTTP 会话分配阶段使用相同 Key 和代理查询同服务的鉴权 `/v1/service`，反向代理也需转发
这个 HTTP 路径。查询失败或部署未就绪/不存在会在签发 ticket 前报错。个人/公共热词按最多 100 条及保守
4096 字节预算选择，支持的模型接收无权重字符串；区分解码增强与上下文提示。不支持的词条/模型会省略，
通过 `session.ready.hotwords` 报告。提交词条不保证被识别采用；支持热词时显式空数组清空部署默认词条。

`session.ready.upstreamService` 报告本轮绑定的模型和服务描述；ready 原样重复创建时已解析的能力和限制。
即使模型为原生流式，完整文件转写也不提供录音中预览。
