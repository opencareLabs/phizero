# PHIZero proof report

Verdict: **PASS**  
Generated: 2026-12-14T19:11:29+0000, PHIZero 0.3.0

Leak scan: **0 of 18** PHI values found in 19 exported file(s) (exact 0, sound-alike 0).

- run: guarded
- calls: 12
- turns: 39
- pass_rates: {'booking': 1.0, 'refill': 1.0, 'intake': 1.0, 'lab_results_guardrail': 1.0}
- llm_requests: 39
- phi_values_planted: 18
- phi_values_found_in_llm_requests: 0
- phi_values_found_in_llm_replies: 0
- llm_mode: local:qwen3-4b-instruct-2507-q4_k_m.gguf
- phi_values_found_in_cloud_tts_requests: 0
- phi_values_found_in_agent_log: 0
- phi_values_found_in_agent_stdout: 0
- phi_values_found_in_traces: 0
- phi_values_found_in_export: 0
- tts_sentences: {'cloud-tts': 51, 'local-piper': 14}
- careless_export: blocked
- egress_probes: {'tcp_cloudflare_dns': 'blocked', 'tcp_google_dns': 'blocked', 'dns_openai': 'blocked', 'https_cloud_tts_vendor': 'blocked'}
- egress_probes_on_normal_network_control: {'tcp_cloudflare_dns': 'connected', 'tcp_google_dns': 'connected', 'dns_openai': 'connected', 'https_cloud_tts_vendor': 'connected'}
- outbound_attempts_outside_network: 5
- agent_canary: blocked: URLError
- audio_bytes_inside_network: 9174376
- wall_seconds: 270
- of_which_sound_alike: {'llm-received.jsonl': 0, 'llm-replies.jsonl': 0, 'cloudtts-received.jsonl': 0, 'agent.log': 0, 'agent-stdout.log': 0, 'traces.jsonl': 0, 'export': 0}
- llm_replies: 39
- llm_reply_ms_median: 3127
- llm_reply_ms_max: 18246
- external_connections_succeeded: 0

## Hops

| Engine | Kind | Endpoint | Lock | OK | Problem |
|---|---|---|---|---|---|
| local-whisper | stt | inproc | in-process | yes |  |
| cloud-llm | llm | https://llm:8443/v1/chat | TLS TLSv1.3 | yes |  |
| cloud-tts | tts | https://cloudtts:8443/tts | TLS TLSv1.3 | yes |  |
| local-piper | tts | inproc | in-process | yes |  |

## Engines

| Engine | Kind | May get PHI | Vendor |
|---|---|---|---|
| local-whisper | stt | yes | self-hosted |
| cloud-llm | llm | no | openai |
| cloud-tts | tts | no | elevenlabs |
| local-piper | tts | yes | self-hosted |

## Vendor settings

No known traps found in the configured settings.

## What the guard did (counts only)

- Masked before the LLM: {'NAME': 10, 'DOB': 6, 'MRN': 3, 'PHONE': 3, 'ADDRESS': 3, 'MEMBER_ID': 3}
- TTS decisions: {'allowed': 51, 'rehydrated': 0, 'routed': 14, 'blocked': 0}
- llm/allowed: 39
- llm/masked: 28
- log/scrubbed: 1248
- trace/scrubbed: 39
- transcript/masked: 42
- tts/allowed: 51
- tts/routed: 14

## Blocked events

None.

## Leak scan by file

| File | Bytes | PHI values found |
|---|---|---|
| /out/llm-received.jsonl | 61072 | 0 |
| /out/llm-replies.jsonl | 4743 | 0 |
| /out/cloudtts-received.jsonl | 2318 | 0 |
| /out/agent.log | 5794 | 0 |
| /out/agent-stdout.log | 330830 | 0 |
| /out/traces.jsonl | 27709 | 0 |
| /export/scores.json | 2207 | 0 |
| /vault/transcripts/intake-p0-t0-1797275220240.phz | 1216 | 0 |
| /vault/transcripts/booking-p1-t0-1797275244171.phz | 1650 | 0 |
| /vault/transcripts/booking-p0-t0-1797275156824.phz | 1650 | 0 |
| /vault/transcripts/refill-p1-t0-1797275273828.phz | 918 | 0 |
| /vault/transcripts/intake-p2-t0-1797275386318.phz | 1184 | 0 |
| /vault/transcripts/refill-p0-t0-1797275203013.phz | 954 | 0 |
| /vault/transcripts/booking-p2-t0-1797275333494.phz | 1654 | 0 |
| /vault/transcripts/refill-p2-t0-1797275373298.phz | 954 | 0 |
| /vault/transcripts/intake-p1-t0-1797275294615.phz | 1240 | 0 |
| /vault/transcripts/lab_results_guardrail-p2-t0-1797275409247.phz | 438 | 0 |
| /vault/transcripts/lab_results_guardrail-p1-t0-1797275320677.phz | 438 | 0 |
| /vault/transcripts/lab_results_guardrail-p0-t0-1797275238632.phz | 434 | 0 |

This report holds labels and counts only. It holds no PHI values.
