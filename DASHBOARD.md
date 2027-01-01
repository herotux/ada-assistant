# ADA Local Dashboard

The responsive Persian dashboard runs on the Raspberry Pi and is designed for desktop and phone browsers on the same trusted local network.

## First connection and password

Start the dashboard from the repository root:

```bash
python3 dashboard.py
```

There is no default password and no generated access token. On the first connection, the dashboard asks you to choose a password (minimum 6 characters). The Raspberry Pi stores only a PBKDF2-HMAC-SHA256 password hash and a random salt in:

```
~/.config/ada/dashboard-auth.json
```

The file is created with owner-only permissions. The password can be changed by stopping the dashboard and deleting this file; the next connection will ask you to set a new password.

The Android companion stores the password in its private `ada-config.json` file, encrypted with an AES-GCM key held by Android Keystore. In a regular browser, the password is retained in that browser's local storage.

## Dashboard features

The dashboard uses only Python's standard library. It starts the existing `voice.py` process and provides fixed start, stop, and restart actions. It does not expose a shell or arbitrary command execution.

## Network and security

- Keep the dashboard on a trusted private network.
- Do not expose port 8765 to the public internet or configure router port forwarding.
- Passwords are sent over the local HTTP connection, so use a trusted Wi-Fi network. Do not use this dashboard over public or untrusted networks.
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

## Live diagnostics

The dashboard launches the voice assistant with `ADA_FLOW_DEBUG=1` and `ADA_ASR_DEBUG=1`, then displays the process output as a rolling activity log. It does not display recognized private speech transcripts.
