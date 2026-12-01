# OpenASRPortal.Management v1

**English** | [简体中文](MANAGEMENT.zh-CN.md)

The public management protocol shared by the web UI, OpenNotes, and OpenDrafts, not a shared code package. HTTP JSON requests use `Authorization: Bearer <management-session-token>`, never the plaintext password. Setup/login are below. Passwords/keys are database-managed, not credential environment variables. Reads are sanitized; upstream keys stay in Portal.

## Endpoints

| Method    | Path                            | Semantics                                                      |
| --------- | ------------------------------- | -------------------------------------------------------------- |
| GET       | /v1/admin/contract              | protocol/version/providers form and field contract             |
| GET       | /v1/admin/profiles              | All profiles, defaultProfileId, managementVersion              |
| POST      | /v1/admin/profiles              | Add profile; duplicate id is 409                               |
| GET       | /v1/admin/profiles/{id}         | Read profile                                                   |
| PATCH     | /v1/admin/profiles/{id}         | Update; missing is 404                                         |
| PUT       | /v1/admin/profiles/{id}         | Idempotent save by id for deployment registration              |
| DELETE    | /v1/admin/profiles/{id}         | Idempotent deletion                                            |
| POST      | /v1/admin/profiles/{id}/test    | Test saved profile or body draft without persistence           |
| POST      | /v1/admin/profiles/{id}/discover | Read LocalASR's active model/capabilities without audio or persistence |
| POST      | /v1/admin/proxy/test           | Admin-only proxy availability and request-time test            |
| GET/PATCH | /v1/admin/settings              | Read/set defaultProfileId                                      |
| GET/POST  | /v1/admin/asr-keys              | Sanitized list / derive named ASR key                          |
| DELETE    | /v1/admin/asr-keys/{id}         | Permanently revoke key and cancel its sessions                 |
| GET       | /v1/admin/asr-keys/{id}/secret  | Admin-only on-demand reveal of decryptable client key          |
| POST      | /v1/admin/asr-keys/{id}/recover | Restore reveal for a legacy hash using matching original value |
| GET       | /v1/admin/usage                 | Duration/token/request statistics by key/upstream and time     |
| PATCH     | /v1/admin/asr-keys/{id}/quota   | Set downstream remaining seconds/tokens                        |
| PATCH     | /v1/admin/profiles/{id}/quota   | Set upstream balances/enabled state                            |

Create/update body:

```json
{
  "id": "my-asr",
  "title": "My recognition service",
  "provider": "openlocalasr",
  "configuration": {
    "endpoint": "ws://127.0.0.1:10095/api-ws/v1/inference",
    "apiKey": "server-key-placeholder"
  }
}
```

id is immutable, up to 100 characters, allowing letters/digits/underscore/hyphen/dot. Provider and endpoint need not be unique: accounts at one endpoint use separate IDs, keys, and quotas. New profiles require explicit apiKey, never inherited. Omitting apiKey on update retains the same provider's key; changing provider does not reuse it. configuration.hasApiKey reports stored status without plaintext.

## Descriptive contract

Provider `deepseek_asr` exposes `apiKey`, fixed `endpoint` (`https://api.deepseek.com/v1/tools/asr`), and `useProxy`. It has no model/language/prompt fields. It advertises complete-recording recognition with no preview, a 120000 ms limit, duration quotas and no session hotwords. See [DeepSeek setup](deepseek-api-setup.md).

Provider `boson_realtime` exposes `apiKey`, fixed `endpoint` (`wss://api.boson.ai/v1/realtime`), fixed `model` (`higgs-stt-3.1`), and `language` (`auto` or two lowercase letters). Legacy `silenceMs` is removed; full audio commits at recording end. It supports duration quotas, not token quotas or session hotwords. See [setup](boson-api-setup.md).

GET contract returns:

```json
{
  "protocol": "OpenASRPortal.Management",
  "version": 1,
  "providers": [
    {
      "id": "openlocalasr",
      "title": "OpenLocalASR · Local speech recognition",
      "fields": [
        {
          "key": "endpoint",
          "label": "WebSocket endpoint",
          "type": "text",
          "required": true,
          "default": "ws://127.0.0.1:10095/api-ws/v1/inference"
        }
      ]
    }
  ]
}
```

Types: text / secret / boolean / number / select. Supported metadata: default, required, readOnly, min/max/step, options, valueType=number, retainWhenOmitted. Consumers render the contract instead of copying Portal's provider validation/default code. Descriptive labels may be localized.

LocalASR profiles expose only `endpoint`, `apiKey` and `useProxy`, never a model selector.
The contract's `profileDiscoveryPath` is `/v1/admin/profiles/{id}/discover`. It accepts the same optional
`provider`/`configuration` draft as `/test`, retaining an omitted key only for the same saved provider.
It returns `{ok: true, service: ...}` (the authenticated LocalASR `/v1/service` snapshot), or
`{ok: false, error: ...}` for a sanitized discovery failure. A successful query may report loading/error;
it does not establish inference readiness. The selected proxy and upstream key apply, without direct
fallback. No profile writes, audio requests or metering occur. Stored legacy `model` fields are ignored
on read and removed on save. Model selection is always owned by LocalASR.

## Defaults and sessions

### Upstream proxy

The contract advertises `proxyTestPath`. `POST /v1/admin/proxy/test` accepts `{proxy?: {url?, username?, password?}, target?: "https://example.com/"}`. Omitted proxy settings use the saved configuration; supplied fields use the same validation/credential-retention rules as saving but never persist. The HTTPS target must have no URL credentials or fragment. The service performs a GET through the proxy, verifies certificates, does not follow redirects, and times out after 10 seconds. Responses contain `ok`, `latencyMs`, an HTTP `status` when received, and a sanitized `error` on failure. HTTP 200–399 is considered available. No ASR credentials or audio are sent and no ASR quota is charged.

Every provider's configuration includes boolean `useProxy` (default `false`), also exposed by the descriptive form contract. Admin settings/profile listings include `proxy: {url, hasCredentials}`; client listings omit global proxy settings. Credentials are never returned.

Use a separate `PATCH /v1/admin/settings` with `{"proxy":{"url":"https://proxy.example:8443"}}`. Only HTTP/HTTPS host/port URLs are accepted; no URL credentials, query or path. Optional `username` and `password` must be supplied together, and are encrypted with the Portal key vault. Omission retains authentication for the same address; two empty strings remove it. Changing or clearing the URL removes old credentials unless new ones are supplied. An empty URL removes the proxy.

Selected upstreams use this proxy for probes and new recognition connections, including LocalASR. Both target and HTTPS-proxy certificates are verified. Unselected profiles connect directly, independent of environment proxy variables. Missing/unreachable proxies fail without direct fallback. Settings changes do not reroute an established socket. Proxy credentials stay separate from upstream authorization; dictionary downloads are outside this setting.

The first profile becomes default. settings can explicitly update the default and `profileOrder`. Omitted client profileId uses default; explicit selection pins that profile. Deleting/disabling/exhausting the default selects the next available profile in order, or none. Edits/deletion never rewrite active provider snapshots; quotas use current state at subsequent submission. See Usage and quotas for missing token reports.

## Standalone web UI

### Database authentication and legacy pairing compatibility (v1)

- `GET /v1/admin/auth/status`: public initialized/passwordMinLength; before initialization, a ten-minute setupChallenge.
- `POST /v1/admin/auth/setup`: `{password,confirmPassword,setupChallenge,pairingCode?}`; one-shot transaction. 201 returns token/expiresInMs/localInputApproved. Already configured is 409, never password overwrite.
- `POST /v1/admin/auth/login`: `{password}`; 200 token/expiresInMs; wrong password 401, throttled 429, uninitialized 409.
- `POST /v1/admin/auth/logout`: management session; revoke current token.
- `POST /v1/local-input/pairings`: native loopback clients only; `{clientId}` (32 hex characters). 201 id/claimToken/userCode/expiresAt/approvalPath/setupRequired.
- `GET /v1/admin/local-input-pairings?code=...`: management session; pairing code, expiry, approved/delivered, never private claim credentials or ASR key.
- `POST /v1/admin/local-input-pairings`: management session; `{code}` explicitly authorizes local-input key. Initial setup may confirm pairingCode too.
- `POST /v1/local-input/pairings/{id}/claim`: native loopback only; `{claimToken}` returns pending or approved/key/keyId/title.
- `POST /v1/local-input/pairings/{id}/ack`: acknowledge only after durable client key storage; claim credentials immediately expire.

Setup/login require application/json and same-origin browser requests. Setup challenges bind caller and Host; forwarded proxy headers do not establish loopback. Pairings expire in ten minutes; old pairings cannot reclaim revoked keys. All auth responses are no-store. See [user guide](user-guide.md) for installation/password recovery.

Native desktop consumers use this HTTP protocol through their main process. Store token/expiresInMs in memory per Portal origin, logout explicitly, and relogin after expiry. Never persist admin passwords or treat short tokens as static keys. Browser requests must be same-origin; Origin:null and other origins are rejected. Electron renderers must not directly make cross-origin management requests. Main-process IPC restricts callers and allowed operations, never arbitrary URL proxying or disabled server origin checks. Legacy pairing remains for old clients; new standalone clients use configured ASR keys, and Windows combined installation uses explicit product entry points.

GET /admin serves UI/same-origin assets. Users log in with the password. An authenticated launcher can POST /v1/admin/ui-tickets for a single-use 60-second ticket. The page exchanges a fragment ticket at /v1/admin/ui-session for a short management token, then immediately removes the fragment. It authorizes management, not recognition. Static resources contain no runtime keys.

## Multiple ASR keys

Only valid short management tokens authorize this protocol; old static admin keys no longer work. POST asr-keys with `{"title":"Local input method"}` returns id/title/prefix/createdAt/revoked and one-time `key`. Input, Drafts, and other devices store their own ASR keys. Multiple keys are supported; none grants management.

GET lists contain no full key/digest; canReveal indicates reveal capability. Authentication still uses SHA-256 digests. For admin reveal/copy, originals are Fernet-authenticated encrypted, with vault key data/asr-key-vault.key, permissions 0600. `/secret` accepts only management sessions and is no-store.

recover uses `{"key":"known-original"}` and must match the specified ID's digest; it cannot replace another key or restore revoked status. Unknown legacy originals cannot be recovered from hashes: derive replacements. Missing vault files give KEY_UNAVAILABLE, never silent key replacement. Back up the vault with the database.

DELETE revocation is irreversible and cleans only this key's connected/pending sessions. Other keys are unaffected. Credential tables use backward-compatible incremental SQLite migrations without changing profiles/upstream keys.

## Management categories

Public Hotword Tables supports multiple-table CRUD, file/online import, preview, publication, and JSON download. `/v1/admin/hotwords/public-dictionaries` is exposed by contract.publicDictionariesPath; independent revisions are below.

Manage User Hotwords on each downstream card operates one personal table per key: add, weight, enable/disable, delete, personal JSON import/export, and individual public-candidate selection. Administrators import/publish TXT/TSV/CSV/JSON/RIME under Public Hotword Tables. Only saved personal terms feed recognition. Admin and client Settings share owner/storage/revision.

Sidebar categories: Service Overview, Upstream ASR, Downstream Clients, Usage and Statistics, Public Hotword Tables, Access and Permissions. Forms, cards, and a bottom status bar are consistent. Upstream manages provider keys/endpoints/models; downstream manages derived client keys. Reveal, copy, and hide are explicit actions; navigation/logout clears revealed values.

Errors use `{error:{code,message,requestId}}`, never unstructured log strings.

## Admin-managed personal lists

Admins need not reveal a key: its digest locates the same owner. These management-session routes use [client API](API.md) fields, term validation, personal JSON, snapshots, and revision semantics.

| Operation                  | Management path                                                       |
| -------------------------- | --------------------------------------------------------------------- |
| GET/PATCH settings         | `/v1/admin/asr-keys/{id}/hotwords`                                    |
| DELETE frequencies         | `/v1/admin/asr-keys/{id}/hotwords/statistics`                         |
| POST preview/save snapshot | `/v1/admin/asr-keys/{id}/hotwords/dictionaries`                       |
| GET/PATCH/DELETE snapshot  | `/v1/admin/asr-keys/{id}/hotwords/dictionaries/{dictionary_id}`       |
| GET catalog/content        | `/v1/admin/hotwords/catalog`, `/v1/admin/hotwords/catalog/{sourceId}` |

Clients/admins edit the same personal table. Stale revision returns 409, never force-overwrite. Snapshot enabled is compatibility metadata, not recognition selection. Public tables use the separate API below.

## Public hotword tables

Collection `/v1/admin/hotwords/public-dictionaries`: GET returns `{dictionaries:[summaries],maxTables:100}`; POST creates/imports. `/{id}` supports GET complete, PATCH update, DELETE. Each public revision is independent of every key's personal revision.

POST example:

```json
{
  "title": "Medical imaging",
  "description": "Domain terms",
  "homepage": "https://example.org/terms",
  "license": "Original term list",
  "enabled": true,
  "format": "text",
  "content": "medical imaging|4\nneural network|3\n"
}
```

title length 1–100; description ≤2000; license ≤500; homepage ≤1000 and empty or HTTP(S). enabled is boolean, default true. Empty content creates an empty table. See client API for formats. Limits: 4 MiB / 50000 terms/table, 100 tables. Success 201 generates public-... ID and revision 1.

`{sourceId:"thuocl-it",preview:true}` downloads/parses a fixed source without storage, returning format/words/report/source/recommendationOnly. content/sourceId are mutually exclusive; arbitrary URLs are rejected. Without preview, import creates a table and may inherit omitted metadata from the source.

PATCH example: `{"revision":1,"title":"New edition","format":"text","content":"medical imaging|5\n","enabled":false}`. Metadata-only changes retain content/source hash; format changes require content. Success returns the complete table with incremented revision. DELETE `{"revision":2}` → `{ok:true}`. Missing: 404 PUBLIC_DICTIONARY_NOT_FOUND; conflict: 409 PUBLIC_DICTIONARY_CONFLICT.

Summaries contain id/revision/title/description/license/homepage/enabled/format/wordCount/createdAt/updatedAt/source/sha256. Full tables add words/report. Words contain text/weight/frequency/position; timestamps are Unix seconds; sha256 covers the last imported/edited UTF-8 body. Reports contain valid/skipped/duplicate counts, warnings, and up to 20 examples.

AI/computing/programming starter tables are seeded only at initialization as tech-ai/tech-computing/tech-programming. Restart never overwrites edits or revives deletions. Unpublishing/deleting does not change selected personal terms/snapshots. external entries are download links, not periodic overwrites of persistent public tables.

Sources include [THUOCL](https://github.com/thunlp/THUOCL), [Rime Ice](https://github.com/iDvel/rime-ice), and [Rime Wanxiang](https://github.com/amzxyz/rime-wanxiang). Preserve actual file origin/license; RIME frequency is not ASR weight. PDFs/scans/articles need external extraction/OCR/tokenization and manual selection. This API provides neither document analysis nor those tools.

## Usage and quotas

`openai_file` and `openai_realtime` are separate profile types with official fixed endpoints. The file profile selects JSON or SSE; Realtime selects live-preview or commit-triggered transcription. Both accept a context prompt and language hints. See [OpenAI setup](openai-api-setup.md). `openlocalasr_file` is an independent 60-second complete-recording profile. Admin/client profiles expose `capabilities.recognition` and `capabilities.limits`; panels show preview timing, stability unit and recording limit. Definitions are in the [recognition contract](recognition-contract.md).

`bailian_qwen_asr` uses `qwen-audio-3.1-asr-flash-streaming`, official WSS `/api-ws/v1/inference`, `language`, `keepDialect`, and server-side `silenceMs` (200–6000, new default 6000; saved values retained). The preview-interval field is removed. Stored HTTP settings migrate on read/save, preserving credentials and quotas. `soniox_realtime` exposes a key, fixed endpoint/model (`stt-rt-v6`), `language`, `endpointDetection` (boolean, default false), and `endpointDelayMs` (500–3000, default 2000; applied only with endpoint detection). See [Bailian setup](bailian-api-setup.md) and [Soniox setup](soniox-api-setup.md).

Doubao new profiles default `enableNonstream` to false. `silenceMs` accepts integer 300–5000, default 5000; it is sent as `end_window_size` only with second-pass enabled. Existing switches and valid values are retained. Stored 200–299 / 5001–6000 values migrate to 300 / 5000 on read and persist on save; new out-of-range patches fail validation. Bailian's independent 200–6000 range is unchanged. See [Doubao configuration](doubao-api-setup.md).

PATCH `/v1/admin/asr-keys/{id}/quota` or `/v1/admin/profiles/{id}/quota` accepts `{"remainingSeconds":900,"remainingTokens":null}`; upstreams also accept enabled. Values are replacement balances, not increments. null means unlimited, 0 exhausted, omitted unchanged; cumulative totals persist. Either exhausted dimension blocks future calls.

Admin quota contains remainingSeconds, remainingTokens, reservedSeconds, availableSeconds, usedSeconds, reportedTokens, tokens, requests, tokenReports, unreportedRequests, enabled, disabledReason, tokenBlocked, exhausted, priority. Without token reports, tokens is null, not 0.

`GET /v1/admin/usage` accepts from/to (Unix seconds or ISO 8601), bucket=hour/day/month, keyId, profileId, timezone (IANA, e.g. Asia/Shanghai). Defaults: last seven days, UTC. Returns total/timeline/keys/profiles/trackingStartedAt/resolutionSeconds and `providerUsage`. Ordinary `/v1/profiles` shows availability, not balances/totals.

`providerUsage` is a list of `{kind,scopes,total}` grouped by `tokens`, `duration` (seconds), or `unknown` (`total:null`). It aggregates the latest cumulative report per session/request or item scope, using session creation time in the returned from/to range and the same keyId/profileId filters. It has no timeline buckets and is distinct from minute-compressed local audio history. Unknown reports can become known; repeats/stale totals never double-charge. The UI shows provider-reported duration and unknown-scope counts. Duration is never converted to tokens, and an absent report is not a zero charge.

Local duration meters accepted source PCM at 32000 bytes/second, not connection wait or resampled output. Debit complete samples atomically; truncate at balance boundaries and finalize normally. Unconnected/expired tickets consume no audio; failure/cancellation retain accepted usage. Upstream audio counts once. File profiles start the request count at submission: zero-sample end and cancellation before end make no request and do not block token quotas for missing usage. A recording that exhausts its duration balance can still submit its already-accepted audio once. Soniox cloud billing uses stream duration including idle time and therefore differs from local audio quotas. Legacy reservation columns remain only for database compatibility and restart recovery.

Admin tests meter upstream only; unsaved drafts use `draft:provider:id`. Audio history is minute-compressed; queries expand to full minutes while debit remains sample-based. Portal is not a provider billing/cloud-balance service.

Tokens use actual upstream usage total_tokens or input_tokens/output_tokens, prompt_tokens/completion_tokens, never text length. Bailian reports cumulative task usage: only increases are debited, duplicate/stale totals do not double-charge, and each task counts as one request/report. Missing reports display unreported; known partial totals remain visible if a task is interrupted. Doubao, LocalASR, Boson and Soniox lack billable token reports and reject token-limited selection. Missing final Bailian usage under a token limit sets tokenBlocked and stops future calls, even if earlier partial usage was reported.

OpenAI usage is scoped to the file request or Realtime item/content. Known token scopes are summed once; mixed duration/unknown scopes retain known token charges but cannot settle a token-limited call successfully. Missing final required token usage sets `tokenBlocked`, including interrupted paid requests. Clearing a local limit does not change provider billing.

Tokens settle at completion, so the task may exceed remaining balance: all actual usage is recorded, balance becomes zero. Streaming admission is serialized within token-limited scopes until cleanup, including errors/cancellation. Lowering a balance cannot undo executed work. Remove token limits/use duration, or confirm restored upstream reporting and reset budget to clear the pause.

Exhausted/missing-required-report upstreams disable automatically. Default selection cycles forward through order; if none is usable, clear it and return NO_UPSTREAM_AVAILABLE. Replenishing auto-exhausted profiles can restore them; manual disables need explicit enablement. Explicitly clearing default is respected when budgets are replenished. profileOrder must contain all profiles exactly once and can update atomically with defaultProfileId. Switching affects new sessions, never splices active recordings.

Usage/balances persist transactionally. Restart releases stale reservations, marks interrupted requests, and pauses token-limited accounts without reports. Deleted profiles/revoked keys retain history. Usage before tracking began is not reconstructed.

## Installation initialization and migration

Initial passwords require at least 12 characters and salted scrypt hashes. Admin sessions default to 30 minutes and revoke on logout. Listen on loopback by default; initialize locally before exposing remote access. Installation never resets an existing password.

With normal user authorization and Portal selected, Windows combined MSI invokes Portal's owner entry to allocate/reuse local-input for the installing user's SID, then hands it to Input's own configuration entry through an ACL-protected file. Keys never enter MSI properties/command lines. Repeated handoff generations do not overwrite later user-selected connections; revoked keys never revive. Standalone/remote installations remain user-configured.

Migrations preserve business data. Old OPENASRPORTAL_ADMIN_KEY/API_KEY are no longer imported. deb removes old credential lines from service.env; Windows clears old apiKey/adminKey from service.json while retaining other runtime parameters. Docker creates no legacy credential JSON. Keys that existed only in old environment variables must be rederived. Password recovery requires the actual existing database directory, revokes management sessions, and preserves ASR keys/business data.
