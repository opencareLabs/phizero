# PHIZero proof report

Verdict: **FAIL**  
Generated: 2026-12-14T12:16:41+0000, PHIZero 0.1.0

Leak scan: **5 of 6** PHI values found in 7 exported file(s).

- run: unguarded
- calls: 4
- turns: 13
- pass_rates: {'booking': 1.0, 'refill': 1.0, 'intake': 1.0, 'lab_results_guardrail': 1.0}
- llm_requests: 13
- phi_values_planted: 6
- phi_values_found_in_llm_requests: 5
- phi_values_found_in_cloud_tts_requests: 0
- phi_values_found_in_agent_log: 5
- phi_values_found_in_agent_stdout: 0
- phi_values_found_in_traces: 5
- phi_values_found_in_export: 0
- tts_sentences: {'cloud-tts': 17, 'local-piper': 0}
- careless_export: blocked
- egress_probes: {'tcp_cloudflare_dns': 'blocked', 'tcp_google_dns': 'blocked', 'dns_openai': 'blocked', 'https_cloud_tts_vendor': 'blocked'}
- egress_probes_on_normal_network_control: {'tcp_cloudflare_dns': 'connected', 'tcp_google_dns': 'connected', 'dns_openai': 'connected', 'https_cloud_tts_vendor': 'connected'}
- outbound_attempts_outside_network: 5
- agent_canary: blocked: URLError
- audio_bytes_inside_network: 2940536
- wall_seconds: 53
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
| /out/llm-received.jsonl | 4373 | 5 |
| /out/cloudtts-received.jsonl | 840 | 0 |
| /out/agent.log | 1993 | 5 |
| /out/agent-stdout.log | 75546 | 0 |
| /out/traces.jsonl | 9298 | 5 |
| /export/scores.json | 1132 | 0 |
| /vault/transcripts | 0 | 0 |

This report holds labels and counts only. It holds no PHI values.
