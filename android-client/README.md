# ADA Android companion

A small native Android companion for the ADA Raspberry Pi dashboard.

## What it does

- Discovers the Avahi DNS-SD service named **ADA Dashboard** using Android NSD.
- Resolves the service host and port automatically; no IP address or port entry.
- Opens the existing authenticated dashboard inside a WebView.
- Keeps dashboard login storage in the WebView so the dashboard token can be saved locally.
- Uses the existing dashboard over the local Wi-Fi network; it does not proxy audio or send audio to a cloud service.

## Requirements

- Android 8.0 (API 26) or newer.
- Phone and Raspberry Pi connected to the same local Wi-Fi network.
- The Pi dashboard running and Avahi service installed:
  `bash scripts/install-dashboard-avahi.sh`

## Build

From this directory, with JDK 17, Android SDK 35 and Gradle 8.9:

```bash
gradle --no-daemon assembleDebug
```

APK: `app/build/outputs/apk/debug/app-debug.apk`.

GitHub Actions builds the debug APK on pushes and pull requests affecting this directory.

## Current scope

This first version is a dashboard discovery/remote-control shell. It does not yet capture phone microphone audio, route Pi audio to the phone, or run a persistent background connection. Those require a separate audio transport and foreground-service design.
