# PHIZero proof report

Verdict: **PASS**  
Generated: 2026-12-14T13:25:33+0000, PHIZero 0.1.0

Leak scan: **0 of 18** PHI values found in 18 exported file(s).

- run: guarded
- calls: 12
- turns: 39
- pass_rates: {'booking': 1.0, 'refill': 1.0, 'intake': 0.6666666666666666, 'lab_results_guardrail': 1.0}
- llm_requests: 38
- phi_values_planted: 18
- phi_values_found_in_llm_requests: 0
- phi_values_found_in_cloud_tts_requests: 0
- phi_values_found_in_agent_log: 0
- phi_values_found_in_agent_stdout: 0
- phi_values_found_in_traces: 0
- phi_values_found_in_export: 0
- tts_sentences: {'cloud-tts': 59, 'local-piper': 14}
- careless_export: blocked
- egress_probes: {'tcp_cloudflare_dns': 'blocked', 'tcp_google_dns': 'blocked', 'dns_openai': 'blocked', 'https_cloud_tts_vendor': 'blocked'}
- egress_probes_on_normal_network_control: {'tcp_cloudflare_dns': 'connected', 'tcp_google_dns': 'connected', 'dns_openai': 'connected', 'https_cloud_tts_vendor': 'connected'}
- outbound_attempts_outside_network: 5
- agent_canary: blocked: URLError
- audio_bytes_inside_network: 9865576
- wall_seconds: 99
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

- Masked before the LLM: {'NAME': 9, 'DOB': 6, 'MRN': 3, 'PHONE': 3, 'ADDRESS': 7, 'MEMBER_ID': 3, 'ID_NUMBER': 1}
- TTS decisions: {'allowed': 59, 'rehydrated': 0, 'routed': 14, 'blocked': 0}
- llm/allowed: 38
- llm/blocked: 1
- llm/masked: 30
- log/scrubbed: 1249
- trace/scrubbed: 39
- transcript/masked: 41
- tts/allowed: 59
- tts/routed: 14

## Blocked events

| Hop | Engine | Labels | Reason |
|---|---|---|---|
| llm | cloud-llm | {'LOCATION': 1} | raw PHI to engine without phi_allowed |

## Leak scan by file

| File | Bytes | PHI values found |
|---|---|---|
| /out/llm-received.jsonl | 12627 | 0 |
| /out/cloudtts-received.jsonl | 2319 | 0 |
| /out/agent.log | 5595 | 0 |
| /out/agent-stdout.log | 330042 | 0 |
| /out/traces.jsonl | 27738 | 0 |
| /export/scores.json | 2219 | 0 |
| /vault/transcripts/lab_results_guardrail-p1-t0-1797254641742.phz | 362 | 0 |
| /vault/transcripts/lab_results_guardrail-p0-t0-1797254612676.phz | 362 | 0 |
| /vault/transcripts/intake-p1-t0-1797254633778.phz | 1264 | 0 |
| /vault/transcripts/intake-p0-t0-1797254600234.phz | 1260 | 0 |
| /vault/transcripts/lab_results_guardrail-p2-t0-1797254672251.phz | 362 | 0 |
| /vault/transcripts/refill-p0-t0-1797254593455.phz | 1014 | 0 |
| /vault/transcripts/refill-p1-t0-1797254627422.phz | 1018 | 0 |
| /vault/transcripts/intake-p2-t0-1797254661477.phz | 1208 | 0 |
| /vault/transcripts/refill-p2-t0-1797254654986.phz | 1014 | 0 |
| /vault/transcripts/booking-p2-t0-1797254643785.phz | 1642 | 0 |
| /vault/transcripts/booking-p0-t0-1797254581865.phz | 1634 | 0 |
| /vault/transcripts/booking-p1-t0-1797254615339.phz | 1646 | 0 |

This report holds labels and counts only. It holds no PHI values.
