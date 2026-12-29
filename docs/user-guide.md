# OpenASRPortal user guide

**English** | [简体中文](user-guide.zh-CN.md)

## Desktop administration

Start the service, then choose **openasrportal-local** in Applications or Start for a local window (loopback port 10287). **openasrportal-remote** opens a terminal with the remote links (port 10187 on all IPv4 interfaces). Keep it open while using the page. Linux provides commands with the same names; Windows provides `.cmd` files in the Portal installation folder. These launchers use the installed service address. For a custom backend run `openasrportal --settings-local --url http://127.0.0.1:12087/admin` or use `--settings-remote --no-open`. Use `--settings-port` for the temporary listener.

Set a password on first use or use the existing management password. In local settings, optionally select **Remember password on this computer for 30 days** to store a device grant instead of the password. Next time, leave the field empty and sign in. Clear the checkbox and sign in to forget it. Resetting the password revokes all device grants. Remote access requires a password and the full launch link including its fragment. Choose a reachable address on a trusted network or private tunnel; HTTP is unencrypted. **Exit settings** or closing the desktop window releases the temporary listener. Use the button in a browser. The gateway and its original `/admin` endpoint stay available.

Windows uses WebView2 (install `.[desktop]` for source use). Linux uses WebKitGTK 4.1 with Python GI (`python3-gi` and `gir1.2-webkit2-4.1` on Debian). Missing desktop components, remote addresses or `OPENASR_UI=browser` select the browser.

When the browser detects Caps Lock in a password field, a reminder appears above the setup or sign-in button. Proxy passwords and provider secrets show it next to the field.

## HTTP/HTTPS proxy

**Test proxy** checks the currently entered settings without saving them. Choose an HTTPS test target (default `https://example.com/`); the panel shows availability and total request time, including proxy connection, TLS and the target response. A successful test verifies that target, not every ASR provider. Editing settings clears the displayed result. Saved authentication is reused only for the same proxy address.

Native packages include a compatible private runtime. Source installations need Python 3.11+ for HTTPS proxies (HTTP proxies also work on Python 3.10).

Open **Proxy** in Portal administration and save an `http://` or `https://` proxy address. Optional authentication is entered separately; select **Update proxy authentication** to replace it, or leave both credential fields empty to remove it. Saved credentials are encrypted and never displayed. Changing the proxy address clears old authentication unless you provide new credentials.

In each upstream profile, select **Use global Proxy** and save. The selection applies to connection tests and new recognition connections for every provider. An unavailable or missing proxy produces an error rather than bypassing it. Unselected profiles connect directly. An empty global address removes the proxy; already-established recognition connections keep their route. HTTPS means TLS to the proxy itself; WSS traffic also verifies the upstream certificate. Use the service machine's trusted CA store for private proxy certificates.

Version **1.4.0**. For service installation, upstream configuration, and client administration. See [recognition API](API.md), [management protocol](MANAGEMENT.md), and [GPL v3](../LICENSE). English control descriptions below include important Chinese labels for the current UI.

For service activation, API keys, and matching Portal settings, see the separate [Doubao Speech](doubao-api-setup.md) and [Alibaba Cloud Model Studio](bailian-api-setup.md) setup guides.

## 1. Logical architecture

### Settings controls

Use the upper-right **中文 / English** dropdown in administration and first-time setup. Switching languages keeps unsaved fields. The refresh icon reloads the page and returns to the selected section.

**Appearance** selects System, Light or Dark and is remembered in this browser. The upper-left logo returns to the overview without discarding form drafts. On narrow screens the category bar scrolls horizontally, including after a reload. Version, Management v1 and connection status are below navigation; **Last management request** measures the latest authenticated browser-to-Portal request through response decoding, not ASR latency or continuous service monitoring. A failed network request clears that timing and marks the connection unavailable until another request succeeds. Upstream usage notes expand on demand.

Each upstream has a separate outlined panel with labeled, read-only fields. **Edit** unlocks that panel; **Save** applies changes and **Cancel** restores its saved values. Fixed provider fields and profile IDs stay read-only. Keys remain concealed; an empty existing-key field retains its value. The **Enabled** switch applies immediately; **Use global Proxy** is edited and saved with the profile. Tests use the currently displayed configuration, including unsaved proxy selection, and report the route, result and elapsed time inside that panel.

New Soniox profiles default to Chinese and English hints (`zh,en`) for mostly Chinese with occasional English. Hint order does not assign language weights. Bailian and Boson default to automatic language detection; existing saved language selections are retained.

Upstream cards show preview timing, stable result unit and recording limit. Choose [OpenAI Realtime](openai-api-setup.md) with `gpt-live-transcribe` for previews during capture; its `gpt-transcribe` option begins transcription after stopping. **OpenAI · Complete recording** sends one WAV after stopping: JSON returns a complete result, SSE displays incremental text after upload. **OpenLocalASR · Complete recording** has no preview and a 60-second round limit. File SSE is not live dictation. Use a client that negotiates the shorter limit; unknown preview timing is not a live-preview promise. See [workflow semantics](recognition-contract.md).

Usage separates local accepted-audio quotas from provider-reported tokens/duration. File cancellation before submission creates no cloud request; cancellation after submission may still incur upstream charges. Unknown usage is displayed explicitly rather than treated as zero.

### 1.1 Portal's position

```text
Input / custom clients
          │ Portal origin + client ASR key
          ▼
Portal: authentication → profile selection → sessions/metering → unified events
          │ upstream endpoint, model, provider key
          ▼
Doubao realtime / Bailian Qwen ASR / OpenLocalASR
```

Portal is a service, not a microphone recorder or text injector. It forwards client audio to recognition upstreams. A profile combines provider, endpoint, model, credentials, and options; one provider can have multiple distinct profile IDs.

Portal owns `portal.db` and its key vault. LocalASR manages model weights independently.

### 1.2 Three separate credentials

| Credential                         | Holder                        | Purpose                                                                      |
| ---------------------------------- | ----------------------------- | ---------------------------------------------------------------------------- |
| Admin password / short login token | Administrator                 | Profiles, client-key derivation/revocation, quotas, dictionaries, statistics |
| Client ASR key                     | Recording client/user         | Profiles, own sessions, personal hotwords                                    |
| Cloud-provider / LocalASR key      | Portal upstream configuration | Actual recognition engine; not distributed to ordinary clients               |

Admin passwords are not ASR keys. Admin logout revokes only that management session, not issued ASR keys.

### 1.3 Default and pinned profiles

Omitted profileId uses Portal default; explicit IDs pin profiles. Disabling/deleting/exhausting default selects the next available profile in order, **without migrating active recordings between models**. Pinned clients never silently fall back.

Input can follow the default or pin a profile. Changing the Portal default does not affect pinned clients.

## 2. Installation and configuration

### 2.1 Deployment choices

Windows normally uses native MSI service; Linux uses deb locally or Docker for container maintenance. Choose matching amd64/arm64 files; run one instance per port.

Native packages include private Python; images include service runtimes, but neither includes cloud accounts or LocalASR models. Download each package's exact `filename.sha256` companion (one package per checksum file). Verify with Linux `sha256sum -c filename.sha256` or Windows `Get-FileHash -Algorithm SHA256 <file>`.

### 2.2 Windows service installation

1. Run `OpenASRPortal_1.4.0_windows_amd64.msi` and authorize service installation.
2. Open http://127.0.0.1:10087/admin. If occupied, identify the existing instance before initializing the wrong service.
3. Complete password/upstream/client setup in §2.5.
4. Check OpenASRPortal in Windows Services. Closing the browser does not stop it.

Default data is `%ProgramData%\OpenASR\portal\data`, with `service.json` in its parent, for standalone, combined and foreground launches. Earlier packages use `%ProgramData%\OpenASRPortal`; see [installation lifecycle](installation.md). Copying Program Files alone is not a data backup.

![Real Portal management page on Windows](images/windows-admin.png)

Windows 11 amd64 service extracted from 1.0.0 MSI, with temporary data/demo profiles. No real upstream recognition was performed; the image does not certify system service installation/upgrades/uninstallation.

### 2.3 Linux deb service

In the download directory, substituting ARM64 when needed:

```bash
sudo apt install ./OpenASRPortal_1.4.0_linux_amd64.deb
systemctl status openasrportal
curl http://127.0.0.1:10087/health
```

Open the same /admin URL. Default data is `/var/lib/OpenASR/portal/data`; service environment is `/var/lib/OpenASR/portal/service.env`. Earlier `/var/lib/openasr/portal`, `/var/lib/openasrportal` and `/etc/openasrportal/service.env` defaults migrate on installation. Daily web administration needs no sudo; an administrator restarts openasrportal after environment changes.

![Real Portal management page on Linux](images/linux-admin.png)

Captured from version 1.0 source on Linux amd64, initialized with a demo LocalASR profile and hidden keys. It illustrates profiles/default/balances, not a real-model connection or new-version acceptance.

### 2.4 Linux Docker bundle

Extract `OpenASRPortal_1.4.0_linux_amd64.tar.gz` for the appropriate architecture and enter its OpenASRPortal directory:

```bash
docker load -i image.tar
cp .env.example .env
mkdir -p data
sudo chown 10001:10001 data
docker compose up -d
docker compose ps
docker compose logs --tail 50 portal
```

For standalone Compose v2 use docker-compose. Defaults publish only host loopback. .env IMAGE selects the imported image; BIND/PORT control host listening; DATA selects persistence. UID 10001 must write a changed DATA directory. Docker Desktop uses host shared-directory permissions.

HTTP `docker compose down` preserves bind-mounted data/. If recreation shows initial setup, inspect changed directories/volumes before creating a second configuration.

### 2.5 Initial management and minimal recognition loop

1. First /admin on fresh data opens setup. Set/confirm a password of **at least 12 characters**; there is no preset Portal admin password.
2. Open Upstream ASR → Add Service (上游 ASR 接入 → 增加服务接入). For local LocalASR, use ID local-main, a descriptive title, provider OpenLocalASR, endpoint `ws://127.0.0.1:10095/api-ws/v1/inference`, and LocalASR's key. Query the current model/service; no model selection is required.
3. Test Upstream Connection (测试上游连接), diagnose, then Save Connection (保存接入配置). The first profile becomes default; use Set Default when needed.
4. Under Downstream Clients (下游客户端), enter a name such as “Office Input,” Derive ASR Key (派生 ASR Key), and copy it.
5. Configure client Portal origin/key, select a usable profile, record a sentence, and await stable finals.
6. Query the matching interval under Usage and Statistics to confirm ownership.

Prepare LocalASR models first if not ready; Portal never downloads/switches its weights. A connection test differs from real microphone/end-to-end recognition. Step 3 alone is not a complete chain.

## 3. Management UI and operations

### 3.1 Layout, refresh, and saving

Six sidebar categories: Service Overview, Upstream ASR, Downstream Clients, Usage and Statistics, Public Hotword Tables, Access and Permissions. Top Refresh rereads server state; the bottom status bar reports results. After logout, sign in again with the password.

There is no global Save All. Profiles, quotas, public dictionaries, and personal hotwords have separate saves. Derive/revoke/disable/default/reorder submit immediately. Testing a draft does not save it. Save or discard before leaving a form; displayed values alone do not prove persistence.

### 3.2 Service overview

Shows profile count, valid key count, and upstream/downstream relationships. Confirm which Portal you accessed and whether resources exist. Counts do not establish enabled profiles, budget, or connectivity.

### 3.3 Common upstream fields

| Field / action             | Meaning                                                                                                                                          |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| Profile ID                 | Unique/immutable; starts alphanumeric, then letters/digits/dot/underscore/hyphen; ≤100 characters; used by pinned clients                        |
| Display name               | Editable human title; include purpose/account ownership                                                                                          |
| Provider                   | Selects fields/protocol; changing an endpoint alone cannot change protocols                                                                      |
| Upstream API key           | Required on creation; same-provider edits may leave blank when “saved, blank retains” is shown; provider changes require a new key; never echoed |
| Test upstream              | Tests draft/saved profile independently of saving; may incur requests/usage                                                                      |
| Save connection            | Persists; changes apply to future sessions                                                                                                       |
| Set default / move up/down | Selects new unpinned sessions and fallback order                                                                                                 |
| Disable / enable / delete  | Disable retains configuration; delete removes it; identify pinned clients first                                                                  |

### 3.4 Provider-specific configuration

**OpenLocalASR**

- Use a Portal-reachable ws:// or wss:// `/api-ws/v1/inference` endpoint.
- Query current model and service reads authenticated `/v1/service`, showing model, readiness, inference type and available realtime/file services. There is no editable model field.
- Use the recognition key issued in LocalASR's **Downstream management**. Change models in LocalASR; the next recording follows automatically. A change before inference admission rejects the bound revision rather than silently switching models.
- No token metering or session personal hotwords; use duration budgets.

**Doubao realtime ASR**

- Official WS endpoint is supplied/read-only.
- Enter the current service API key; choose an actually enabled model resource, including seedasr/bigasr duration/concurrent families.
- Second-pass recognition defaults off for new profiles, avoiding its upstream VAD. Existing enabled profiles retain the switch. The silence window accepts 300–5000 ms, default 5000; old out-of-range values migrate to the nearest boundary. See [Doubao settings](doubao-api-setup.md).
- Multiple accounts use separate profiles, keys, order, and quotas.

**Bailian Qwen ASR Streaming**

- Enter the workspace DashScope WSS endpoint with `/api-ws/v1/inference`. See [Bailian setup](bailian-api-setup.md).
- Current model is read-only `qwen-audio-3.1-asr-flash-streaming`; authorize this exact model.
- Language can be automatic or explicit when known.
- Audio streams once over WebSocket; partials come directly from the model. Stored HTTP profiles migrate on read, preserving keys and quotas.
- Server-side silence segmentation: 200–6000 ms, new default 6000. Older saved thresholds remain unchanged; increase them manually to tolerate thinking pauses. This does not fully disable upstream segmentation.
- Preserve Dialect defaults off; enable as needed, with model-dependent results.

**Boson AI · Higgs STT**

- Use the official read-only WebSocket endpoint and `higgs-stt-3.1` model with a Boson API key.
- Language is `auto` or a two-letter hint; there is no local silence threshold.
- All audio uploads live, including pauses; completed text arrives on stop. No local cutting, word-by-word previews or session hotwords. Use duration quotas.
- See [Boson setup and protocol behavior](boson-api-setup.md).

**Soniox · Real-time speech recognition**

- Fixed `stt-rt-v6` model and official WebSocket endpoint; API key authenticates during the handshake.
- Language `auto` or language hints; endpoint detection defaults off. Maximum endpoint delay (500–3000 ms, default 2000) applies only when detection is enabled.
- Real partials, final on stop by default, and context hotwords. Use audio-duration quotas; Soniox bills connection duration separately. See [Soniox setup](soniox-api-setup.md).

**DeepSeek · Speech recognition**

- Enter a DeepSeek API key; the official `/v1/tools/asr` endpoint is read-only.
- One complete WAV upload after stopping, up to 120 seconds, with automatic language detection and no live preview or session hotwords.
- Use duration quotas. Input follows the negotiated limit through its existing Portal connection. See [DeepSeek setup](deepseek-api-setup.md).

### 3.5 Client keys: issue, reveal, revoke

Name keys by user or separately metered device. Give users Portal origin/key, not admin/provider credentials.

View / Copy (查看 / 复制) decrypt on demand. Hide/navigation/logout clear revealed page values, not the system clipboard. Legacy hash-only records cannot be reversed; recover reveal with the known original or derive a replacement.

**Revocation is irreversible** and cancels only that key's active/pending sessions. Rotate by issuing/updating clients first, then revoking old keys.

### 3.6 Quotas are new remaining balances

Both profile/client cards support remaining duration. UI units are **minutes**, converted internally to seconds. Upstreams with real token reports also allow token balances.

- Blank = unlimited; 0 = exhausted.
- Saving 60 means “60 minutes remain now,” not “add 60.”
- Either duration/token exhaustion blocks further recognition.
- Check enabled state too; replenishment does not override manual disablement.
- Actual cumulative tokens debit by differences and settle at task completion; final usage may exceed balance. Missing reports are not zero. Do not apply token budgets to unmetered upstreams.

These are local Portal budgets, not cloud bills. Cloud rounding and Soniox's connection-duration billing affect comparisons.

### 3.7 Usage and statistics

Set start/end, hour/day/month buckets, and all or specific client key/profile, then Query Statistics (查询统计). Last 7 Days restores a recent range.

The UI displays its query timezone (browser timezone), totals, trends, and both group details. Compare timezone/interval across devices. No independent timezone selector exists; automated management queries may specify one.

Downstream duration measures submitted PCM, not waiting. Upstream counts uploaded audio once; admin tests count upstream only. Failure/cancellation do not erase usage. Time queries cover whole-minute boundaries; quotas debit by samples, not minute rounding.

### 3.8 Public hotword tables

1. Add Public Table (新增公共表): title, description, origin webpage, actual dictionary license/source notes; save generates ID.
2. Choose UTF-8 or paste text. TXT supports one term/line or term|weight; TSV, CSV, JSON, RIME .dict.yaml also work.
3. Parse / Preview Content (解析 / 预览正文), inspect report/count/search, fix encoding/columns/invalid terms.
4. Enable Publish to Client Catalog (发布到客户端推荐目录), then Save Public Table (保存公共表).
5. Clients still select individual terms and save personal lists; publication never forces all terms on users.

Limits: 4 MiB / 50000 valid terms/table, 100 tables. Split large dictionaries by domain. Online sources download into editable independent tables, not continuous repository synchronization. RIME data is parsed, not executed. PDFs/Sogou binary dictionaries cannot be parsed directly.

Updates/unpublishing/deletion leave saved personal words unchanged. Preserve third-party source/licenses rather than substituting project GPL.

### 3.9 Admin-managed personal lists and permissions

On a key card, Manage User Hotwords (管理用户热词表), add terms/weights 1–5, enable/disable individually, enable the master switch, then Save This Key's Hotwords (保存此 Key 的热词设置). Limit 2000; disabled terms persist; master-off pauses all.

Personal JSON merges by term, taking imported weight/state. Add public candidates individually and save. Client/admin edit the same revisioned list; refresh/merge conflicts. Use separate keys for separate spaces.

Access and Permissions shows current origin and management/recognition boundaries, without a listening-address control. Service environment/Compose controls binding. A displayed loopback address is not usable from another PC.

## 4. Advanced configuration and workflows

### 4.1 Remote HTTPS and container networking

Establish the local loop first. Docker's standalone compose.https.yaml publishes NGINX 80/443, keeps Portal inside the container network, and defaults to portal-data named volume.

1. Prepare nginx:1.28-alpine and a certificate covering actual DNS/IP.
2. Place tls/server.crt and tls/server.key. See [complete deployment instructions](../packaging/deployment/README.md) for generation/trust/rotation.
3. Start with `docker compose -f compose.https.yaml up -d`. **Do not stack it with compose.yaml.**
4. Set OPENASRPORTAL_HTTPS_BIND in .env to the intended interface before exposing access. Clients use the certificate-covered HTTPS origin directly.
5. Old HTTP data/ does not enter the new volume automatically. Stop/back up, change the HTTPS Portal mount to that directory, verify permissions, then start if retaining it.

Inside a container, 127.0.0.1 is that container. Use a LocalASR service name on the same network, or configured host.docker.internal for a host service listening on a reachable interface. Cross-Compose names require a shared network.

Clients need public certificates only; private keys stay server-side. Browser/Python/Node trust stores may differ. Proxies must forward WS Upgrade and permit streaming finalization.

### 4.2 Multiple upstreams and users

Create “daily cloud,” “local offline,” and “backup account” profiles, order them, and set default. Input needing fallback leaves profile ID empty; fixed-model devices specify IDs. Verify default changes with a new recording; active sessions retain snapshots.

Issue each user a key/budget and query usage separately. Same-key devices share hotwords/budget. Splitting one cloud account into profiles does not split the provider's budget; Portal only keeps independent local accounting.

### 4.3 Backup and migration

Stop service, then back up **the entire data directory/volume**, at minimum portal.db/asr-key-vault.key, plus deployment settings/certificates. Copying a live main DB can omit WAL; omitting the vault can prevent full-key reveal.

Stop the target, restore everything/ownership, start, and verify admin login, profiles, keys, hotwords, balances. Retain Docker project names or explicitly migrate volumes when moving deployment directories. down -v deletes volumes and is not ordinary shutdown.

### 4.4 Forgotten password and upgrades

Do not delete the database. Use interactive recovery on the actual data host:

```powershell
# Administrator PowerShell, default installation
& "$env:ProgramFiles/OpenASRPortal/python/python.exe" -B -m openasrportal.entrypoints.admin --data-dir "$env:ProgramData/OpenASR/portal/data"
```

```bash
sudo -u openasrportal /usr/bin/openasrportal --data-dir /var/lib/OpenASR/portal/data --reset-admin-password
```

Source uses its own Python with `-m openasrportal.entrypoints.admin --data-dir <actual-directory>`. Recovery revokes management sessions while retaining profiles/ASR keys/business data. Never pass plaintext passwords as arguments.

Before upgrading, back up/end recognition. Afterward check health/login/upstream, then a client sentence. Standalone packages do not configure Input; combined MSI local handoff is separate. Uninstall retains data by default; delete only with explicit cleanup.

## 5. Frequently asked questions

### Health is OK; why does the client fail?

Health proves liveness only. Check key, existing/enabled profile, budget, upstream authentication/model. Start with the client error, then profile test. Management tokens are not ASR keys.

### Why is the key field blank after editing the address?

Secrets are not echoed. “Saved” indicates retained server value; same-provider omission preserves it, provider changes need a new value. New profiles never inherit another key.

### No upstream, or replenishment still fails?

Check positive balance, manual disablement, missing-report token blocks, and usable default order. Clients pinned to disabled IDs need a different selection; changing default alone cannot help.

### Why are upstream minutes greater than speaking time?

Admin tests count upstream only. Compare submitted PCM, uploaded audio, and cloud billing separately. Soniox bills stream duration including idle time; Portal counts audio. Bailian token reports are cumulative per streaming task and are not summed across events.

### Why does publication not give users every hotword?

Public tables are recommendations. Users/admins select terms, save, and enable the personal list. LocalASR discovers deployment capabilities, forwards supported terms without weights, and reports unsupported omissions. Upstream limits still apply.

### Restored backup recognizes, but key reveal fails?

Authentication digests and encrypted originals are separate. Restore the matching vault; legacy hashes cannot be reversed. Recover with known originals or rotate replacement keys.

### Docker shows setup, 502, or unreachable addresses?

Setup: inspect DATA/volume/project name. 502: inspect health/NGINX logs. LocalASR failures: test reachability from Portal's container. Use each HTTP/HTTPS file's own -f and avoid mixed volumes/ports.

### Correct password is rejected?

Check origin/instance/session expiry; frequent attempts may throttle. Open the actual Portal /admin: local HTML or other-site cross-origin submissions are rejected.

Report deployment, ports, steps, error codes/requestId, removing passwords, keys, databases, and private keys. See [testing](testing.md) for real-recognition, service-installation, and HTTPS acceptance boundaries.

## Themes

Import the same `.json.openasr_theme` file in each application to share its light and dark palettes.

Open **Manage themes** in Overview or the setup page. New installations start with the default palette. Select **Import theme** and choose a local file. The browser stores up to 32 OpenASR Theme v1 files (16 KiB each) per site. **Use** switches palettes. **Delete** removes the imported copy and restores default colors if active. The downloaded file and light/dark preference are preserved.
