# Connect OpenLocalASR to Portal

**English** | [简体中文](localasr-setup.zh-CN.md)

Use this guide for Portal 1.14.0 with [OpenLocalASR 1.1.0](https://github.com/MarmaladeCat/OpenASRLocal/releases). LocalASR runs models on its own headless server and provides its own `/admin` console. Install optional self-contained runtimes and prepare models using the [LocalASR user guide](https://github.com/MarmaladeCat/OpenASRLocal/blob/main/docs/user-guide.md).

## Prepare the recognition service

1. Choose the matching Linux/Windows CPU package or Linux Docker deployment. Packages do not contain model weights. Download the desired model to the same model directory used at service startup.
2. In LocalASR `/admin` → **Downstream management**, create a recognition key for Portal and copy it when displayed. It is separate from the Portal client ASR key.
3. In LocalASR `/admin`, prepare and activate a deployment, then wait for ready. Portal follows the active model, including in shared mode; it does not select a deployment. Authenticated `/v1/service` reports the model, service types and readiness. Public health alone does not establish inference readiness.

## Fill the Portal card

Open `/admin` → **Upstream ASR → Add service connection**. For an existing card, choose **Edit**.

| Field | Initial value |
| --- | --- |
| Profile ID / name | For example, `local-main` / “Local recognition” |
| Provider | OpenLocalASR |
| WebSocket endpoint | Same-host, noncontainer service: `ws://127.0.0.1:10095/api-ws/v1/inference` |
| Upstream API key | The recognition key issued by LocalASR |
| Use proxy | Normally off for local/LAN access |

The address is reached by Portal, not by the browser. In separate containers use a service name on their shared network, such as `ws://localasr:10095/api-ws/v1/inference`, only if that is your actual service name. Container loopback refers to that container. Remote TLS deployments use `wss://` with a valid certificate and the same path.

Choose **Test upstream connection**; it uses the current form/proxy choice and displays the result inside the card. A successful test does not save changes: click **Save**, leave **Enabled** on, then set default or select the profile in a client. **Cancel** discards edits. If proxy routing is needed, first configure/test the global HTTP/HTTPS proxy; an unavailable enabled proxy fails without direct fallback.

## Verify speech and troubleshoot

**Query current model and service** is a separate read-only operation. It displays the active model,
deployment, readiness, native-streaming versus offline-segmented inference, and realtime/file services.
It submits no audio and charges no ASR quota. There is no model input or selector. Change models in
LocalASR; the next recording discovers the current one. Old stored model fields are ignored on read
and removed on save; keys, addresses and quotas are retained.

For an explicit complete-recording workflow, select **OpenLocalASR · Complete recording** (`openlocalasr_file`) and use `http://127.0.0.1:10095/api/v1/services/aigc/multimodal-generation/generation` (or the actual remote HTTPS endpoint). Keep the same active model and service key. Portal buffers one round in memory, then sends one 16 kHz WAV request after stopping. It returns no preview and limits each round to 60 seconds; the client must negotiate `effectiveSessionLimits`. The existing `openlocalasr` WS profile remains separate, with preview timing determined by the model rather than inferred from WebSocket transport.

Clients use Portal's HTTP(S) URL and a Portal-issued ASR key. Try short Chinese and English phrases using a model that supports them; stop and wait for final text. The page-language dropdown is not a model-language setting. This adapter does not expose a language-list field; recognition languages and partial-result behavior depend on the selected LocalASR model.

- Connection refused/timeout: confirm service host, published port, container network and the backend's route.
- Unauthorized: use the LocalASR service key in the upstream, not the Portal admin password or client ASR key.
- Model not ready: inspect `/v1/service`, weights and loading/error state in LocalASR.
- Discovery missing: upgrade LocalASR to a build exposing `/v1/service`; Portal never guesses a model.
- Model changed during startup/recording: start a new recording. Revision checks prevent silent model changes; audio is not automatically replayed.
- API health works but recognition fails: verify runtime dependencies and real audio; health is a liveness check. Token accounting is unavailable; use duration quotas.

Portal queries the authenticated `/v1/service` on the same service during HTTP session allocation for both
file and WS recognition. Reverse proxies must forward this HTTP path as well. The same per-profile proxy
and key apply; failed discovery or an unready active model fails before issuing a ticket.
`session.ready.upstreamService` reports the bound model and service descriptor; ready repeats the resolved
creation capabilities and limits. File transcription remains preview-free even for a streaming model.
Personal/public hotwords are selected within 100 entries and a conservative 4096-byte budget.
Supported deployments receive plain strings, without weights; decoder bias and context prompts remain
distinct. Unsupported terms/models are omitted and reported in `session.ready.hotwords`; submitted
terms are not a guarantee of recognition. Explicit supported empty terms clear deployment defaults.
