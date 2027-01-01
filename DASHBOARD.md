# ADA Local Dashboard

The responsive Persian dashboard runs on the Raspberry Pi and is designed for desktop and phone browsers on the same trusted local network.

## Start

From the repository root:

```bash
python3 dashboard.py
```

The terminal prints the LAN URL and a random access token. Open the URL on your phone and enter that token. The token is also stored in `~/.config/ada/dashboard.token` with owner-only permissions.

The dashboard uses only Python's standard library. It starts the existing `voice.py` process and provides fixed start, stop, and restart actions. It does not expose a shell or arbitrary command execution.

## Network and security

- Keep the dashboard on a trusted private network.
- Do not expose port 8765 to the public internet or configure router port forwarding.
- The dashboard requires its access token for status and control API requests.
- To rotate the token, stop the dashboard, remove `~/.config/ada/dashboard.token`, and start the dashboard again. A new token will be generated and printed.
- Override the bind address or port with `ADA_DASHBOARD_HOST` and `ADA_DASHBOARD_PORT` if needed.

## Live diagnostics

The dashboard launches the voice assistant with `ADA_FLOW_DEBUG=1` and `ADA_ASR_DEBUG=1`, then displays the process output as a rolling activity log. These diagnostics are useful for identifying whether the wake listener, command capture, or ASR session is active. The dashboard does not display recognized private speech transcripts.
