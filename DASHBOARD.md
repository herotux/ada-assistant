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

## Automatic service discovery (Avahi)

To advertise the dashboard on the local network for compatible discovery clients, run this once from the repository root:

```bash
bash scripts/install-dashboard-avahi.sh
```

This installs the Avahi service definition for `_http._tcp` on port 8765 (or `ADA_DASHBOARD_PORT` if configured). You can inspect it with:

```bash
avahi-browse -rt _http._tcp
```

The advertisement is DNS-SD discovery metadata; it does not guarantee that every Android browser resolves the `.local` hostname. Chrome's `DNS_PROBE_FINISHED_NXDOMAIN` is a hostname-resolution issue, separate from whether the dashboard is reachable by IP. A future ADA Android client can use Android Network Service Discovery (NSD) to discover this service without asking the user to enter an IP or port.

## Live diagnostics

The dashboard launches the voice assistant with `ADA_FLOW_DEBUG=1` and `ADA_ASR_DEBUG=1`, then displays the process output as a rolling activity log. These diagnostics are useful for identifying whether the wake listener, command capture, or ASR session is active. The dashboard does not display recognized private speech transcripts.
