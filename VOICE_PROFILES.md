# ADA Voice Profiles and Speaker Recognition

ADA uses local speaker embeddings through sherpa-onnx. Profile metadata, embedding
vectors, and enrollment recordings stay on the Raspberry Pi under
`~/.local/state/ada/identity/` (or `ADA_STATE_DIR/identity/`). Directories are
restricted to the current OS user (0700); profile data and recordings are 0600.

## Install the offline speaker engine

From the repository root:

```bash
./install-voice.sh
```

The installer adds the `sherpa-onnx` Python package to ADA's isolated virtual
environment and downloads the 3D-Speaker ERes2Net ONNX embedding model into
`third_party/speaker-recognition/`. Runtime inference is local and uses CPU.

## Create and enroll the owner profile

```bash
.venv/bin/python voice/identity.py add "حمید" --permissions general,music,system_status,notes,reminders,email_read,email_search
.venv/bin/python voice/identity.py list
.venv/bin/python voice/identity.py enroll PROFILE_ID --seconds 7
.venv/bin/python voice/identity.py enroll PROFILE_ID --seconds 7
.venv/bin/python voice/identity.py enroll PROFILE_ID --seconds 7
```

Replace `PROFILE_ID` with the ID printed by `add`. Enrollment records a clean
sample and computes its speaker embedding. Use a quiet room, speak naturally,
and vary the words and intonation between samples. Each profile retains up to
ten samples and corresponding embeddings. Existing WAV-only samples from the
earlier profile-storage prototype must be enrolled again to generate embeddings.

When a sufficiently long utterance containing «آدا» matches an enrolled profile,
ADA greets the person by their profile name, e.g. «سلام حمید، ...». Very short
one-word wake utterances may not contain enough speech for speaker embeddings;
for initial testing, say «آدا، صدای منو می‌شنوی؟» rather than only «آدا».
Each follow-up utterance is independently checked again. If no profile matches,
the score is weak, two profiles are too close, the model is missing, or inference
fails, ADA silently discards the utterance. No partial transcript is printed.

## Manage profiles and permissions

```bash
.venv/bin/python voice/identity.py add "سمیرا" --permissions general,music
.venv/bin/python voice/identity.py grant PROFILE_ID reminders
.venv/bin/python voice/identity.py grant PROFILE_ID vehicle
.venv/bin/python voice/identity.py revoke PROFILE_ID email_read
.venv/bin/python voice/identity.py list
.venv/bin/python voice/identity.py remove PROFILE_ID
```

Supported permission identifiers:

- `general`: general commands, time/date, weather, and simple conversation
- `music`: playback and music controls
- `system_status`: device status and diagnostics
- `notes`: private notes
- `reminders`: reminders and agenda
- `email_read`: check/read email
- `email_search`: search email
- `email_mark_read`: mark email as read (still requires the existing spoken confirmation)
- `vehicle`: simulated vehicle controls
- `terminal`: open a local terminal
- `admin`: assistant shutdown and future owner-only administration

A command is silently ignored if the identified profile lacks the required
permission. Permission names are checked by ADA before dispatching a command.

## Recognition tuning

The initial conservative defaults are:

- `ADA_SPEAKER_THRESHOLD=0.60`: minimum cosine similarity
- `ADA_SPEAKER_MARGIN=0.05`: minimum gap between the best and second-best profile
- `ADA_SPEAKER_THREADS=1`: ONNX inference threads

These are configurable environment variables. Do not lower the threshold just
to make recognition easier: first collect several clean samples and test known
and unknown speakers in the actual room and microphone setup. A higher threshold
reduces false accepts but may reject the owner's voice more often.

## Dashboard settings

The authenticated local dashboard exposes runtime controls in `~/.config/ada/settings.json`:
- Speaker verification on/off, speaker similarity threshold and ambiguity margin.
- Wake-word sensitivity and command listening timeout.
- Tiny-Ava voice selection (Mana / Parisa), speed, pitch shift/range, output gain, player and microphone guard interval.
- Wake phrase template enrollment using the Raspberry Pi microphone.

Disabling speaker verification removes the voice-profile permission gate: anyone within microphone range can issue commands. The dashboard restarts ADA when settings are saved so startup-bound options take effect. The settings file is private (0600) and does not contain dashboard or email passwords.

## Security boundary

Speaker embeddings are biometric identifiers and should be treated as private.
They are stored locally and are not sent to a cloud service by this feature.

Voice matching is not equivalent to strong authentication. The selected
pretrained model is a general speaker-embedding model and has not yet been
calibrated for this particular Persian-speaking user, room, microphone, or
Raspberry Pi. It is also not a certified anti-spoofing/liveness detector:
someone playing a recording of an enrolled voice may be able to fool it.
Therefore do not rely on voice matching alone to protect high-impact actions,
credentials, financial operations, or confidential email. Keep sensitive
operations behind an additional confirmation or a separate trusted channel.

The live and push-to-talk command paths both require a recognized enrolled
profile. Unknown or ambiguous speakers receive no spoken response.
