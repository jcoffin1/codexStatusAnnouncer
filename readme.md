# Codex Access Toolkit — legacy baseline

This repository preserves an older Codex Status Announcer baseline. For the actively maintained add-on, use [ChatGPT Desktop Access](https://github.com/jcoffin1/chatgpt-desktop-access).

# Codex Status Announcer

Codex Status Announcer exposes live Codex desktop progress through NVDA speech
and braille in both browse mode and focus mode.

## Settings

Open **NVDA Settings > Codex Status Announcer** to configure:

- Minimal or Full progress labels (Full is the default).
- Speech and braille independently.
- Optional redaction of likely secrets and personal data.
- The interval for elapsed working-time updates.
- A recurring “Still working in background” pulse in Minimal and Full modes,
  with gentle alternating two-note earcons.
- Individual progress categories.
- Plain-language Codex commentary updates in both Minimal and Full modes.
- Completion sounds and sanitized diagnostic logging.
- Brief category earcons for every announcement, including while speech is
  enabled. Activity and success patterns rise, while failures descend.
- Idle polling frequency.

The **Test current announcement outputs** button verifies the selected speech
and braille channels, including progress sounds. The **Test command progress sound** button plays the command tone
directly, regardless of the current speech settings. Press **NVDA+Shift+P** to
repeat the latest progress message.

Press **NVDA+Shift+V** to switch between Minimal and Full announcements without
opening Settings.

## Privacy

Full mode may speak commands, paths, file names, URLs, and search terms. NVDA's
debug log records spoken output, regardless of the add-on's sanitized internal
logging. Enable redaction or Minimal mode before sharing an NVDA log, and review
logs for private data before sending them to anyone.

## Braille timing

Progress uses NVDA's standard braille flash-message mechanism. Its duration is
controlled by NVDA's global braille message-timeout setting.
