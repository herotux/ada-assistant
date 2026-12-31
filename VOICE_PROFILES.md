# ADA Voice Profiles

ADA's local speaker-profile foundation is available through `voice/identity.py`.
Profiles and enrollment recordings are stored on the Raspberry Pi under
`~/.local/state/ada/identity/` (or `ADA_STATE_DIR/identity/`). The directory
is restricted to the current operating-system user (0700); profile metadata and
recordings are restricted to that user (0600).

## Create and enroll profiles

Run these commands from the repository root:

```bash
python3 voice/identity.py add "حمید" --permissions general,music,system_status,notes,reminders,email_read,email_search
python3 voice/identity.py list
python3 voice/identity.py enroll PROFILE_ID --seconds 6
python3 voice/identity.py enroll PROFILE_ID --seconds 6
```

Use the ID printed by `add` in the enrollment commands. Record in a quiet room,
speak naturally, and use more than one sample with normal variation. Up to ten
sample recordings are retained per profile.

## Permission management

```bash
python3 voice/identity.py grant PROFILE_ID music
python3 voice/identity.py revoke PROFILE_ID email_read
python3 voice/identity.py remove PROFILE_ID
```

Supported permission identifiers:

- `general`: harmless general commands
- `music`: music playback and controls
- `system_status`: device status and diagnostics
- `notes`: private notes
- `reminders`: personal reminders and agenda
- `email_read`: read/check email
- `email_search`: search email
- `email_mark_read`: mark email as read (should also require explicit confirmation)
- `admin`: reserved for future owner-only administration

## Security and current implementation boundary

This commit implements private profile storage, sample enrollment, and a
per-profile permission policy API. It does **not** yet identify a speaker from
live microphone audio. The enrolled WAV files are training/enrollment material,
not proof of identity. Until a tested speaker-embedding model, similarity
threshold, anti-replay/liveness checks, and live-audio integration are in place,
ADA must not treat a profile as authenticated or grant its permissions.

The live assistant's current wake-word/command path is intentionally unchanged
in this foundation commit. The next implementation stage is to add an offline
speaker-embedding backend and evaluate it on the Raspberry Pi. Once identity
confidence is calibrated, unknown or ambiguous voices will be discarded silently
as requested. Sensitive actions should require a second confirmation even after
speaker recognition.
