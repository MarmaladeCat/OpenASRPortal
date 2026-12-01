# DeepSeek speech recognition setup

**English** | [简体中文](deepseek-api-setup.zh-CN.md)

OpenASRPortal connects to the official DeepSeek **Speech to Text** API using an API key. Input uses this profile through Portal's public v1 protocol.

## Obtain and configure a key

1. Sign in to the [DeepSeek Platform](https://platform.deepseek.com/), create an API key, and ensure the account has access to Speech to Text and sufficient balance.
2. Open Portal `/admin`, sign in, and choose **Upstream ASR → Add upstream service → DeepSeek · Speech recognition**.
3. Give the profile an ID/title and enter the DeepSeek key. The endpoint is fixed to `https://api.deepseek.com/v1/tools/asr`. No model or language setting is required.
4. Optionally enable **Use global Proxy** after configuring Portal's HTTP/HTTPS proxy. Otherwise the request connects directly.
5. Save and test the profile. The connection test submits synthetic silence and can incur a small charge; it verifies access, not speech accuracy.
6. Set this profile as default or explicitly select it in Input. Input's Portal card uses the **Portal client ASR key**, not the DeepSeek key. Combined installations retain their existing Portal connection.

On edits, leaving the key field blank retains that profile's saved key. Client APIs never disclose the upstream key.

## Recording behavior and limits

The official API is non-streaming: Portal buffers the recording in bounded memory and sends it once after `audio.end`, as `multipart/form-data` with only a `file` field and `Authorization: Bearer <key>`. It reads `request_id`, `text`, and `duration_ms` from the JSON response.

- The API accepts PCM16 WAV or Ogg Opus, up to **120 seconds / 8 MiB**. Portal always sends mono 16 kHz PCM16 WAV; 120 seconds plus its WAV header is below 8 MiB.
- Input negotiates the **120-second** limit, including pre-ready capture and stop-time audio, and automatically stops at that limit. Press the shortcut again after finalization to start another recording.
- There is no preview while recording, no local silence splitting, and no automatic retry or replay. Complete text arrives after stopping and is committed once.
- The service detects language automatically, including Chinese, Cantonese and English. The API has no language, model, prompt or session-hotword parameters; personal vocabulary is retained but not sent to this provider.
- Empty recordings finish locally without a request. Cancelling before submission discards buffered audio. Cancelling after submission stops waiting but cannot guarantee a supplier refund.

Portal applies its existing 75-second upload budget and a separate 120-second recognition budget. These are application timeouts, independent of DeepSeek's documented ten-minute upload limit. File cache reservations are released on upload completion or cleanup.

## Quotas and errors

Use **duration quotas**, not token quotas. Portal counts accepted source samples; DeepSeek bills audio duration rounded up to whole seconds. Portal's local balances are not the DeepSeek account balance, and its usage totals do not reconcile vendor rounding automatically. Consult the current official pricing rather than assuming a fixed rate.

- **401 / 403:** verify the DeepSeek key and API access.
- **402:** check account balance.
- **400 / 413:** invalid audio/request or file too large.
- **408 / 504:** upload or recognition timed out.
- **429 / 503:** account concurrency limit or busy service; try a new recording later.

Upstream response bodies are not exposed as error messages. A failed recording is not automatically submitted again.

## References and implementation

- [Official Speech to Text guide](https://api-docs.deepseek.com/guides/asr/)
- [Official API reference](https://api-docs.deepseek.com/api/asr/)
- [DeepSeek open-source cloud speech provider](https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/experimental/speech-to-text-deepseek)
- [DeepSeek voice-input architecture](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/voice-input.md)

The Portal adapter follows the documented multipart/API-key contract and the open-source provider's complete-recording lifecycle. It implements API-key access, not DeepSeek account sign-in. Synthetic wire/UI tests do not establish real-cloud recognition quality; use public speech and a temporary key for separate acceptance.
