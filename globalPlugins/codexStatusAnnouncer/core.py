"""NVDA-independent parsing and privacy helpers for Codex activity."""

import re

CATEGORY_SETTING = {"thinking": "announceThinking", "working": "announceWorking", "command": "announceCommands", "search": "announceSearches", "file": "announceFiles", "build": "announceBuilds", "tool": "announceTools", "completion": "announceCompletions", "other": "announceOther"}

TONE_PATTERNS = {
	"thinking": ((392, 45), (440, 45)),
	"working": ((440, 45),),
	"command": ((523, 55), (659, 65)),
	"search": ((659, 50), (784, 60)),
	"file": ((494, 45), (587, 55)),
	"build": ((587, 55), (698, 70)),
	"tool": ((698, 55),),
	"completion": ((659, 55), (784, 55), (988, 85)),
	"failure": ((659, 65), (523, 65), (392, 100)),
	"other": ((392, 50),),
	"commentary": ((554, 45),),
	"backgroundPulse1": ((392, 35), (523, 55)),
	"backgroundPulse2": ((440, 35), (587, 55)),
}


def tonePattern(category, message=""):
	"""Return a short earcon pattern for a progress category and message."""
	message = str(message or "").lower()
	if category == "completion" and any(word in message for word in ("fail", "error", "cancel")):
		return TONE_PATTERNS["failure"]
	return TONE_PATTERNS.get(category, TONE_PATTERNS["other"])


def outputActions(speechEnabled, speechOff, brailleEnabled, progressSoundsEnabled, toneCategory):
	"""Return which output channels should be used for one announcement."""
	speechUnavailable = not speechEnabled or speechOff
	return {
		"speech": bool(speechEnabled and not speechUnavailable),
		"braille": bool(brailleEnabled),
		"tone": bool(progressSoundsEnabled and toneCategory),
	}


def nextBusyState(currentBusy, category="", commentary=False):
	"""Update task activity without allowing final commentary to restart it."""
	if commentary:
		return bool(currentBusy)
	if category:
		return category != "completion"
	return bool(currentBusy)


def shouldClearBusyAfterStatusGap(currentBusy, gapSeconds, graceSeconds=2.0):
	"""Return whether an active task should be cleared after status disappears."""
	return bool(currentBusy) and float(gapSeconds) >= float(graceSeconds)


def statusDetails(label):
	"""Return ``(category, minimal message)`` for a recognized activity label."""
	text = " ".join(str(label or "").split())
	lower = text.lower()
	if not lower:
		return "", ""
	if lower.startswith(("file edit complete", "file editing complete", "file edited")):
		return "completion", "File edit finished"
	if lower.startswith(("compiled", "transpiled")):
		return "completion", "Compilation finished"
	if lower.startswith(("searched the web", "search complete", "search finished")):
		return "completion", "Web search finished"
	if lower.startswith("ran"):
		hasSearch = "search" in lower and "web" in lower
		if hasSearch:
			return "completion", "Command and web search finished"
		# Codex normally formats completed shell activity as "Ran <command>"
		# without including the literal word "command".
		return "completion", "Command finished"
	if lower.startswith(("command failed", "failed command", "process failed")):
		return "completion", "Command failed"
	if lower.startswith(("command succeeded", "process succeeded")):
		return "completion", "Command finished"
	if lower.startswith(("finished", "completed", "done", "cancelled", "canceled")):
		return "completion", "Finished"
	if lower == "read" or lower.startswith(("read ", "read:", "inspected", "reviewed")):
		return "completion", "Reading finished"
	if lower.startswith(("wrote", "created")):
		return "completion", "Writing finished"
	if lower.startswith(("edited", "updated", "modified", "applied", "patched")):
		return "completion", "Changes finished"
	if lower.startswith(("generated", "built")):
		return "completion", "Generation finished"
	if lower.startswith(("planning", "thinking")):
		return "thinking", "Thinking"
	if lower.startswith(("working", "processing")):
		return "working", "Working"
	if lower.startswith(("analyzing", "analysing")):
		return "working", "Analyzing"
	if lower.startswith(("running", "executing")):
		if "search" in lower and ("web" in lower or "internet" in lower):
			return "search", "Searching the web"
		return "command", "Running command"
	if lower.startswith("searching"):
		return "search", "Searching the web"
	if lower.startswith(("reading", "inspecting", "reviewing")):
		return "file", "Reading"
	if lower.startswith(("writing", "creating")):
		return "file", "Writing"
	if lower.startswith(("file edit", "editing", "updating", "modifying")):
		return "file", "Editing file" if lower.startswith("file edit") else "Editing"
	if lower.startswith(("applying", "patching")):
		return "file", "Applying changes"
	if lower.startswith(("compiling", "transpiling", "generating", "building", "testing")):
		if lower.startswith(("compiling", "transpiling")):
			return "build", "Compiling"
		if lower.startswith("testing"):
			return "build", "Running tests"
		return "build", "Generating"
	if lower.startswith(("using", "calling")):
		return "tool", "Using tool"
	if lower.startswith("waiting"):
		return "other", "Waiting"
	return "", ""


def redactSensitive(text):
	text = " ".join(str(text or "").split())
	text = re.sub(r"(?i)(https?://[^\s?]+)\?\S+", r"\1?[query redacted]", text)
	text = re.sub(r"(?i)\b[\w.-]+@[\w.-]+\.[a-z]{2,}\b", "[email redacted]", text)
	text = re.sub(r"(?i)\b(api[_-]?key|token|secret|password|passwd|pwd|authorization)\s*[:=]\s*([^\s;]+)", r"\1=[redacted]", text)
	text = re.sub(r"(?i)(C:\\Users\\)[^\\\s]+", r"\1[user]", text)
	text = re.sub(r"(?i)(/home/|/users/)[^/\s]+", r"\1[user]", text)
	return text


def statusMessage(label, translate=lambda text: text, verbosity="minimal", redact=False):
	text = " ".join(str(label or "").split())
	category, minimal = statusDetails(text)
	if not category:
		return ""
	if verbosity == "full":
		return redactSensitive(text) if redact else text
	return translate(minimal)


def firstStatusLabel(*labels):
	for label in labels:
		text = " ".join(str(label or "").split())
		if statusDetails(text)[0]:
			return text
	return ""


def elapsedSeconds(label):
	match = re.search(r"(?i)\b(?:for\s+)?(\d+)\s*s(?:ec(?:ond)?s?)?\b", str(label or ""))
	return int(match.group(1)) if match else None


def completedTextDelta(text, spokenOffset=0):
	"""Return newly completed streamed sentences and the updated offset."""
	text = " ".join(str(text or "").split())
	spokenOffset = min(max(int(spokenOffset or 0), 0), len(text))
	end = 0
	for match in re.finditer(r"[.!?](?:[\"'”’\)]*)($|\s)", text):
		end = match.end()
	if end <= spokenOffset:
		return "", spokenOffset
	return text[spokenOffset:end].strip(), end
