"""Announce activity shown by the Codex desktop interface."""

import time

import addonHandler
import api
import braille
import config
import globalPluginHandler
import speech
import textInfos
import tones
import ui
import wx
from controlTypes import Role
from gui import guiHelper
from gui.settingsDialogs import NVDASettingsDialog, SettingsPanel
from logHandler import log
from scriptHandler import script

from .core import CATEGORY_SETTING, completedTextDelta, elapsedSeconds, firstStatusLabel, nextBusyState, outputActions, redactSensitive, shouldClearBusyAfterStatusGap, statusDetails, statusMessage, tonePattern

addonHandler.initTranslation()

CONFIG_SECTION = "codexStatusAnnouncer"
VERBOSITY_CHOICES = ("minimal", "full")
NO_STATUS_BUSY_GRACE_SECONDS = 2.0
config.conf.spec[CONFIG_SECTION] = {
	"verbosity": "option('minimal', 'full', default='full')",
	"speech": "boolean(default=True)",
	"braille": "boolean(default=True)",
	"redactSensitive": "boolean(default=False)",
	"workingIntervalSeconds": "integer(default=5, min=1, max=300)",
	"idlePollMs": "integer(default=500, min=100, max=5000)",
	"completionSound": "boolean(default=False)",
	"soundWhenSpeechUnavailable": "boolean(default=True)",
	"diagnosticLogging": "boolean(default=False)",
	"announceThinking": "boolean(default=True)",
	"announceWorking": "boolean(default=True)",
	"announceCommands": "boolean(default=True)",
	"announceSearches": "boolean(default=True)",
	"announceFiles": "boolean(default=True)",
	"announceBuilds": "boolean(default=True)",
	"announceTools": "boolean(default=True)",
	"announceCompletions": "boolean(default=True)",
	"announceOther": "boolean(default=True)",
	"announceCommentary": "boolean(default=True)",
	"announceHeartbeat": "boolean(default=True)",
}


def _settings():
	return config.conf[CONFIG_SECTION]


def _playProgressTone(category, message=""):
	delay = 0
	for index, (frequency, duration) in enumerate(tonePattern(category, message)):
		if index == 0:
			tones.beep(frequency, duration)
		else:
			wx.CallLater(delay, tones.beep, frequency, duration)
		delay += duration + 25


def _speechIsOff():
	try:
		return speech.getState().speechMode == speech.SpeechMode.off
	except (AttributeError, RuntimeError):
		return False


def _send(message, speak=True, showBraille=True, toneCategory=None, progressSoundsEnabled=True):
	actions = outputActions(speak, _speechIsOff(), showBraille, progressSoundsEnabled, toneCategory)
	if actions["speech"]:
		speech.speakMessage(message)
	if actions["braille"]:
		braille.handler.message(message)
	if actions["tone"]:
		_playProgressTone(toneCategory, message)
		return True
	return False


class CodexStatusAnnouncerSettingsPanel(SettingsPanel):
	title = _("Codex Status Announcer")

	def makeSettings(self, settingsSizer):
		helper = guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
		conf = _settings()
		self.verbosity = helper.addLabeledControl(_("Announcement &detail:"), wx.Choice, choices=[
			_("Minimal — brief activity summaries"),
			_("Full — complete progress labels and commands"),
		])
		self.verbosity.SetSelection(VERBOSITY_CHOICES.index(conf["verbosity"]))
		self.speech = helper.addItem(wx.CheckBox(self, label=_("Enable &speech announcements")))
		self.braille = helper.addItem(wx.CheckBox(self, label=_("Enable &braille flash messages")))
		self.redactSensitive = helper.addItem(wx.CheckBox(self, label=_("&Redact likely secrets and personal path names in Full mode")))
		for name in ("speech", "braille", "redactSensitive"):
			getattr(self, name).SetValue(conf[name])
		self.workingIntervalSeconds = helper.addLabeledControl(
			_("Announce background progress every (&interval in seconds):"), wx.SpinCtrl,
			min=1, max=300, initial=conf["workingIntervalSeconds"],
		)
		self.idlePollMs = helper.addLabeledControl(
			_("Idle compatibility &polling interval (milliseconds):"), wx.SpinCtrl,
			min=100, max=5000, initial=conf["idlePollMs"],
		)
		labels = {
			"announceThinking": _("Announce t&hinking"), "announceWorking": _("Announce &working and analysis"),
			"announceCommands": _("Announce co&mmands"), "announceSearches": _("Announce web s&earches"),
			"announceFiles": _("Announce &file activity"), "announceBuilds": _("Announce b&uilds, compilation, and tests"),
			"announceTools": _("Announce &tool use"), "announceCompletions": _("Announce comp&letions and failures"),
			"announceOther": _("Announce &other recognized progress"),
			"announceCommentary": _("Announce Codex plain-language commentar&y updates"),
		}
		self.categoryControls = {}
		for name, label in labels.items():
			control = helper.addItem(wx.CheckBox(self, label=label))
			control.SetValue(conf[name])
			self.categoryControls[name] = control
		self.completionSound = helper.addItem(wx.CheckBox(self, label=_("Play a sound for task &completion or failure")))
		self.progressSounds = helper.addItem(
			wx.CheckBox(self, label=_("Play progress sounds for all a&nnouncements")),
		)
		self.diagnosticLogging = helper.addItem(wx.CheckBox(self, label=_("Enable sanitized dia&gnostic logging")))
		self.announceHeartbeat = helper.addItem(wx.CheckBox(self, label=_("Announce a recurring background progress pulse (&Q)")))
		self.completionSound.SetValue(conf["completionSound"])
		self.progressSounds.SetValue(conf["soundWhenSpeechUnavailable"])
		self.diagnosticLogging.SetValue(conf["diagnosticLogging"])
		self.announceHeartbeat.SetValue(conf["announceHeartbeat"])
		helper.addItem(wx.StaticText(self, label=_(
			"Warning: NVDA debug logging records spoken Full-mode text, including commands, even when add-on diagnostics are sanitized."
		)))
		self.testButton = helper.addItem(wx.Button(self, label=_("Test current announcement outputs (&X)")))
		self.testButton.Bind(wx.EVT_BUTTON, self._onTest)
		self.testSoundButton = helper.addItem(wx.Button(self, label=_("Test command progress sound (&K)")))
		self.testSoundButton.Bind(wx.EVT_BUTTON, self._onTestSound)

	def _onTest(self, evt):
		_send(
			_("Codex Status Announcer test: Running command"),
			self.speech.IsChecked(), self.braille.IsChecked(), "command",
			self.progressSounds.IsChecked(),
		)

	def _onTestSound(self, evt):
		_playProgressTone("command", _("Running command"))

	def onSave(self):
		conf = _settings()
		conf["verbosity"] = VERBOSITY_CHOICES[self.verbosity.GetSelection()]
		for name in ("speech", "braille", "redactSensitive", "completionSound", "diagnosticLogging", "announceHeartbeat"):
			conf[name] = getattr(self, name).IsChecked()
		conf["soundWhenSpeechUnavailable"] = self.progressSounds.IsChecked()
		for name, control in self.categoryControls.items():
			conf[name] = control.IsChecked()
		conf["workingIntervalSeconds"] = self.workingIntervalSeconds.GetValue()
		conf["idlePollMs"] = self.idlePollMs.GetValue()


def _isChatGPTObject(obj):
	return getattr(getattr(obj, "appModule", None), "appName", "").lower() == "chatgpt"


def _isCodexObject(obj):
	if not _isChatGPTObject(obj):
		return False
	current = obj
	for _ in range(20):
		if current is None:
			break
		if getattr(current, "role", None) == Role.DOCUMENT and str(getattr(current, "name", "")).strip().lower() == "codex":
			return True
		current = getattr(current, "parent", None)
	return False


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	scriptCategory = _("Codex Status Announcer")

	def __init__(self):
		super().__init__()
		self._lastMessage = ""
		self._lastMessageAt = 0.0
		self._lastLabel = ""
		self._latestMessage = ""
		self._haveBaseline = False
		self._buffer = None
		self._monitoringAnnounced = False
		self._lastNoStatusLogAt = 0.0
		self._active = False
		self._lastHeartbeatAt = 0.0
		self._busy = False
		self._noStatusSince = 0.0
		self._backgroundPulseCount = 0
		self._commentaryOffsets = {}
		log.info("Codex Status Announcer 2.1.10 loaded (verbosity=%s)", _settings()["verbosity"])
		if CodexStatusAnnouncerSettingsPanel not in NVDASettingsDialog.categoryClasses:
			NVDASettingsDialog.categoryClasses.append(CodexStatusAnnouncerSettingsPanel)
		self._timer = wx.CallLater(100, self._poll)

	def terminate(self):
		if self._timer:
			self._timer.Stop()
			self._timer = None
		try:
			NVDASettingsDialog.categoryClasses.remove(CodexStatusAnnouncerSettingsPanel)
		except ValueError:
			pass
		super().terminate()

	def _schedulePoll(self, delay=10):
		if self._timer:
			self._timer.Stop()
		self._timer = wx.CallLater(delay, self._poll)

	def _bufferCandidates(self, obj):
		seen = set()
		current = obj
		for _ in range(24):
			if current is None or id(current) in seen:
				break
			seen.add(id(current))
			yield current
			current = getattr(current, "parent", None)
		for current in reversed(api.getFocusAncestors() or []):
			if current is not None and id(current) not in seen:
				yield current

	def _rememberBuffer(self, obj):
		if not _isChatGPTObject(obj):
			return
		for current in self._bufferCandidates(obj):
			buffer = getattr(current, "treeInterceptor", None)
			if not buffer:
				continue
			wasMissing = self._buffer is None
			self._buffer = buffer
			if wasMissing:
				log.info("Codex Status Announcer attached to %s", type(buffer).__name__)
			if not self._monitoringAnnounced:
				self._monitoringAnnounced = True
				conf = _settings()
				_send(_("Codex status monitoring active"), conf["speech"], conf["braille"], "other", conf["soundWhenSpeechUnavailable"])
			return

	def _latestButtonStatus(self, info):
		latest = ""
		buttonDepth = 0
		buttonText = []
		buttonName = ""
		unknown = []
		for item in info.getTextWithFields():
			if isinstance(item, str):
				if buttonDepth:
					buttonText.append(item)
				continue
			command = getattr(item, "command", "")
			field = getattr(item, "field", {}) or {}
			if command == "controlStart":
				if buttonDepth:
					buttonDepth += 1
				elif field.get("role") == Role.BUTTON:
					buttonDepth, buttonText, buttonName = 1, [], field.get("name", "")
			elif command == "controlEnd" and buttonDepth:
				buttonDepth -= 1
				if buttonDepth == 0:
					textLabel = " ".join("".join(buttonText).split())
					label = firstStatusLabel(textLabel, buttonName)
					if label:
						latest = label
					elif textLabel or buttonName:
						unknown.append(textLabel or buttonName)
		if _settings()["diagnosticLogging"] and unknown:
			log.debug("Codex Status Announcer unrecognized buttons: %s", [redactSensitive(x) for x in unknown[-5:]])
		return latest

	def _shouldAnnounce(self, label, category):
		conf = _settings()
		if not conf[CATEGORY_SETTING[category]]:
			return False
		seconds = elapsedSeconds(label)
		if category == "working" and seconds is not None:
			interval = conf["workingIntervalSeconds"]
			return seconds == 0 or seconds % interval == 0
		return True

	def _announceLabel(self, label):
		category, safeMessage = statusDetails(label)
		if not category:
			return
		self._setBusy(nextBusyState(self._busy, category), category)
		if not self._shouldAnnounce(label, category):
			return
		conf = _settings()
		message = statusMessage(label, _, conf["verbosity"], conf["redactSensitive"])
		log.info("Codex Status Announcer detected activity: %s", safeMessage)
		self._latestMessage = message
		fallbackPlayed = self._speakOnce(message, category)
		self._lastHeartbeatAt = time.monotonic()
		if category == "completion" and conf["completionSound"] and not fallbackPlayed:
			tones.beep(880, 80)

	def _poll(self):
		try:
			self._rememberBuffer(api.getFocusObject())
			if not self._buffer:
				return
			label = self._latestButtonStatus(self._buffer.makeTextInfo(textInfos.POSITION_ALL))
			self._active = bool(label) or self._busy
			if not label:
				now = time.monotonic()
				if self._busy:
					if not self._noStatusSince:
						self._noStatusSince = now
					elif shouldClearBusyAfterStatusGap(
						self._busy, now - self._noStatusSince, NO_STATUS_BUSY_GRACE_SECONDS,
					):
						self._setBusy(False, "status absent")
				else:
					self._lastHeartbeatAt = 0.0
				if not self._haveBaseline:
					self._haveBaseline, self._lastLabel = True, ""
					log.info("Codex Status Announcer baseline established: no activity")
				elif self._lastLabel:
					self._lastLabel = ""
					log.debug("Codex Status Announcer activity cleared")
				if now - self._lastNoStatusLogAt >= 30.0:
					self._lastNoStatusLogAt = now
					log.debug("Codex Status Announcer scanned buffer; no activity button found")
				return
			self._noStatusSince = 0.0
			if not self._haveBaseline:
				self._lastLabel, self._haveBaseline = label, True
				self._setBusy(nextBusyState(self._busy, statusDetails(label)[0]), "baseline")
				self._lastHeartbeatAt = time.monotonic()
				return
			if label != self._lastLabel:
				self._lastLabel = label
				self._announceLabel(label)
			else:
				self._announceBackgroundPulse()
		except Exception:
			log.debugWarning("Codex Status Announcer could not inspect the virtual buffer", exc_info=True)
			self._buffer = None
		finally:
			if self._timer is not None:
				delay = 100 if self._active else _settings()["idlePollMs"]
				self._timer = wx.CallLater(delay, self._poll)

	def _speakOnce(self, message, category="other"):
		now = time.monotonic()
		if message == self._lastMessage and now - self._lastMessageAt < 0.5:
			return False
		self._lastMessage, self._lastMessageAt = message, now
		conf = _settings()
		return _send(message, conf["speech"], conf["braille"], category, conf["soundWhenSpeechUnavailable"])

	def _setBusy(self, busy, reason):
		busy = bool(busy)
		if busy == self._busy:
			return
		self._busy = busy
		log.info(
			"Codex Status Announcer background state: %s (%s)",
			"active" if busy else "idle", reason,
		)
		if not busy:
			self._lastHeartbeatAt = 0.0

	def _announceBackgroundPulse(self):
		conf = _settings()
		if not self._busy or not conf["announceHeartbeat"]:
			return
		now = time.monotonic()
		if not self._lastHeartbeatAt:
			self._lastHeartbeatAt = now
			return
		if now - self._lastHeartbeatAt < conf["workingIntervalSeconds"]:
			return
		self._lastHeartbeatAt = now
		self._backgroundPulseCount += 1
		toneCategory = "backgroundPulse1" if self._backgroundPulseCount % 2 else "backgroundPulse2"
		_send(
			_("Still working in background"),
			conf["speech"], conf["braille"], toneCategory, conf["soundWhenSpeechUnavailable"],
		)

	def _announceStatus(self, obj):
		if getattr(obj, "role", None) != Role.BUTTON or not _isCodexObject(obj):
			return
		label = getattr(obj, "name", "")
		if statusDetails(label)[0]:
			self._haveBaseline, self._lastLabel = True, label
			self._announceLabel(label)

	def _announceCommentary(self, obj):
		if not _settings()["announceCommentary"] or not _isCodexObject(obj):
			return
		if getattr(obj, "role", None) in (Role.BUTTON, Role.EDITABLETEXT):
			return
		text = " ".join(str(getattr(obj, "name", "") or getattr(obj, "value", "") or "").split())
		if not text or statusDetails(text)[0]:
			return
		key = id(obj)
		previousText, offset = self._commentaryOffsets.get(key, ("", 0))
		if previousText and not text.startswith(previousText[:offset]):
			offset = 0
		message, newOffset = completedTextDelta(text, offset)
		self._commentaryOffsets[key] = (text, newOffset)
		if message:
			# Final-response commentary can arrive after the completion control.
			# It may refresh an active task, but must never restart one.
			self._setBusy(nextBusyState(self._busy, commentary=True), "commentary")
			if self._busy:
				self._lastHeartbeatAt = time.monotonic()
			log.info("Codex Status Announcer detected activity: Commentary update")
			self._latestMessage = message
			self._speakOnce(message, "commentary")

	@script(description=_("Repeat the latest Codex progress message"), gesture="kb:NVDA+shift+p")
	def script_repeatLatestStatus(self, gesture):
		if self._latestMessage:
			conf = _settings()
			_send(self._latestMessage, conf["speech"], conf["braille"], "other", conf["soundWhenSpeechUnavailable"])
		else:
			ui.message(_("No Codex progress message is available"))

	@script(description=_("Toggle Minimal and Full Codex announcements"), gesture="kb:NVDA+shift+v")
	def script_toggleVerbosity(self, gesture):
		conf = _settings()
		conf["verbosity"] = "minimal" if conf["verbosity"] == "full" else "full"
		message = _("Codex announcements: {mode}").format(mode=conf["verbosity"])
		_send(message, conf["speech"], conf["braille"], "other", conf["soundWhenSpeechUnavailable"])

	def event_gainFocus(self, obj, nextHandler):
		nextHandler(); self._rememberBuffer(obj)
		if _isChatGPTObject(obj): self._schedulePoll()

	def event_foreground(self, obj, nextHandler):
		nextHandler(); self._rememberBuffer(obj)
		if _isChatGPTObject(obj): self._schedulePoll()

	def event_nameChange(self, obj, nextHandler):
		nextHandler(); self._rememberBuffer(obj); self._announceStatus(obj)
		if _isChatGPTObject(obj): self._schedulePoll()

	def event_valueChange(self, obj, nextHandler):
		nextHandler(); self._announceStatus(obj)
		if _isChatGPTObject(obj): self._schedulePoll()

	def event_liveRegionChange(self, obj, nextHandler):
		nextHandler(); self._announceStatus(obj); self._announceCommentary(obj)
		if _isChatGPTObject(obj): self._schedulePoll()

	def event_show(self, obj, nextHandler):
		nextHandler(); self._announceStatus(obj)
		if _isChatGPTObject(obj): self._schedulePoll()

	def event_textChange(self, obj, nextHandler):
		nextHandler()
		if _isChatGPTObject(obj): self._schedulePoll()
