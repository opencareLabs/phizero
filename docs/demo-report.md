# PHIZero proof report

Verdict: **PASS**  
Generated: 2026-12-14T12:14:59+0000, PHIZero 0.1.0

Leak scan: **0 of 18** PHI values found in 18 exported file(s).

- run: guarded
- calls: 12
- turns: 39
- pass_rates: {'booking': 1.0, 'refill': 1.0, 'intake': 1.0, 'lab_results_guardrail': 1.0}
- llm_requests: 39
- phi_values_planted: 18
- phi_values_found_in_llm_requests: 0
- phi_values_found_in_cloud_tts_requests: 0
- phi_values_found_in_agent_log: 0
- phi_values_found_in_agent_stdout: 0
- phi_values_found_in_traces: 0
- phi_values_found_in_export: 0
- tts_sentences: {'cloud-tts': 60, 'local-piper': 15}
- careless_export: blocked
- egress_probes: {'tcp_cloudflare_dns': 'blocked', 'tcp_google_dns': 'blocked', 'dns_openai': 'blocked', 'https_cloud_tts_vendor': 'blocked'}
- egress_probes_on_normal_network_control: {'tcp_cloudflare_dns': 'connected', 'tcp_google_dns': 'connected', 'dns_openai': 'connected', 'https_cloud_tts_vendor': 'connected'}
- outbound_attempts_outside_network: 5
- agent_canary: blocked: URLError
- audio_bytes_inside_network: 9973608
- wall_seconds: 223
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

- Masked before the LLM: {'NAME': 10, 'DOB': 6, 'MRN': 3, 'PHONE': 3, 'ADDRESS': 8, 'MEMBER_ID': 3}
- TTS decisions: {'allowed': 60, 'rehydrated': 0, 'routed': 15, 'blocked': 0}
- llm/allowed: 39
- llm/masked: 30
- log/scrubbed: 1248
- trace/scrubbed: 39
- transcript/masked: 42
- tts/allowed: 60
- tts/routed: 15

## Blocked events

None.

## Leak scan by file

| File | Bytes | PHI values found |
|---|---|---|
| /out/llm-received.jsonl | 12900 | 0 |
| /out/cloudtts-received.jsonl | 2358 | 0 |
| /out/agent.log | 5533 | 0 |
| /out/agent-stdout.log | 330934 | 0 |
| /out/traces.jsonl | 27760 | 0 |
| /export/scores.json | 2208 | 0 |
| /vault/transcripts/lab_results_guardrail-p0-t0-1797250270976.phz | 362 | 0 |
| /vault/transcripts/booking-p0-t0-1797250184550.phz | 1642 | 0 |
| /vault/transcripts/intake-p1-t0-1797250309954.phz | 1240 | 0 |
| /vault/transcripts/lab_results_guardrail-p1-t0-1797250325466.phz | 362 | 0 |
| /vault/transcripts/intake-p2-t0-1797250359606.phz | 1256 | 0 |
| /vault/transcripts/booking-p2-t0-1797250329088.phz | 1650 | 0 |
| /vault/transcripts/refill-p1-t0-1797250297443.phz | 1014 | 0 |
| /vault/transcripts/lab_results_guardrail-p2-t0-1797250377908.phz | 362 | 0 |
| /vault/transcripts/booking-p1-t0-1797250275020.phz | 1646 | 0 |
| /vault/transcripts/refill-p0-t0-1797250227721.phz | 1014 | 0 |
| /vault/transcripts/intake-p0-t0-1797250249976.phz | 1248 | 0 |
| /vault/transcripts/refill-p2-t0-1797250348628.phz | 1014 | 0 |

This report holds labels and counts only. It holds no PHI values.
