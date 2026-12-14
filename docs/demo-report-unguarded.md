# PHIZero proof report

Verdict: **FAIL**  
Generated: 2026-12-14T19:14:16+0000, PHIZero 0.3.0

Leak scan: **6 of 6** PHI values found in 8 exported file(s) (exact 4, sound-alike 2).

- run: unguarded
- calls: 4
- turns: 13
- pass_rates: {'booking': 1.0, 'refill': 1.0, 'intake': 1.0, 'lab_results_guardrail': 1.0}
- llm_requests: 13
- phi_values_planted: 6
- phi_values_found_in_llm_requests: 6
- phi_values_found_in_llm_replies: 1
- llm_mode: local:qwen3-4b-instruct-2507-q4_k_m.gguf
- phi_values_found_in_cloud_tts_requests: 1
- phi_values_found_in_agent_log: 6
- phi_values_found_in_agent_stdout: 0
- phi_values_found_in_traces: 6
- phi_values_found_in_export: 0
- tts_sentences: {'cloud-tts': 14, 'local-piper': 0}
- careless_export: blocked
- egress_probes: {'tcp_cloudflare_dns': 'blocked', 'tcp_google_dns': 'blocked', 'dns_openai': 'blocked', 'https_cloud_tts_vendor': 'blocked'}
- egress_probes_on_normal_network_control: {'tcp_cloudflare_dns': 'connected', 'tcp_google_dns': 'connected', 'dns_openai': 'connected', 'https_cloud_tts_vendor': 'connected'}
- outbound_attempts_outside_network: 5
- agent_canary: blocked: URLError
- audio_bytes_inside_network: 2904696
- wall_seconds: 98
- of_which_sound_alike: {'llm-received.jsonl': 2, 'llm-replies.jsonl': 0, 'cloudtts-received.jsonl': 0, 'agent.log': 2, 'agent-stdout.log': 0, 'traces.jsonl': 2, 'export': 0}
- llm_replies: 13
- llm_reply_ms_median: 3461
- llm_reply_ms_max: 16744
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

- Masked before the LLM: nothing
- TTS decisions: {'allowed': 0, 'rehydrated': 0, 'routed': 0, 'blocked': 0}

## Blocked events

None.

## Leak scan by file

| File | Bytes | PHI values found |
|---|---|---|
| /out/llm-received.jsonl | 20506 | 6 |
| /out/llm-replies.jsonl | 1585 | 1 |
| /out/cloudtts-received.jsonl | 833 | 1 |
| /out/agent.log | 2023 | 6 |
| /out/agent-stdout.log | 75548 | 0 |
| /out/traces.jsonl | 9328 | 6 |
| /export/scores.json | 1133 | 0 |
| /vault/transcripts | 0 | 0 |

This report holds labels and counts only. It holds no PHI values.
