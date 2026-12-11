# -*- coding: UTF-8 -*-
# Clipboard NVDA - global plugin
# Copyright (C) 2026 Muhammed Musthafa RV Edappal
# This file is covered by the GNU General Public License version 2.
# See the file COPYING.txt for more details.
#
# Announces and plays sound cues for:
#   * text selection changes (number of selected characters)
#   * copy  (Ctrl+C, Ctrl+Insert, and clipboard changes made in other ways)
#   * cut   (Ctrl+X, Shift+Delete)
#   * paste (Ctrl+V, Shift+Insert)
# There is no settings panel: the add-on works as soon as NVDA restarts after installation.

import ctypes
import os
import time

import addonHandler
import api
import globalPluginHandler
import nvwave
import speech
import ui
import wx
from logHandler import log
from scriptHandler import script

addonHandler.initTranslation()

_SOUNDS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sounds")
SOUND_SELECT = os.path.join(_SOUNDS_DIR, "select.wav")
SOUND_COPY = os.path.join(_SOUNDS_DIR, "copy.wav")
SOUND_CUT = os.path.join(_SOUNDS_DIR, "cut.wav")
SOUND_PASTE = os.path.join(_SOUNDS_DIR, "paste.wav")

# How often (milliseconds) the clipboard sequence number is checked
# to catch copies made through menus, context menus or toolbar buttons.
_CLIPBOARD_POLL_MS = 400
# After a keyboard copy/cut, clipboard changes in this window (seconds) are not announced again.
_GESTURE_SUPPRESS_SECONDS = 1.5
_CF_UNICODETEXT = 13

_user32 = ctypes.windll.user32


def playCue(path):
	"""Play a cue .wav file asynchronously through NVDA's wave player."""
	try:
		nvwave.playWaveFile(path)
	except Exception:
		log.debugWarning("Clipboard NVDA: could not play %s" % path, exc_info=True)


def _clipboardSequence():
	try:
		return _user32.GetClipboardSequenceNumber()
	except Exception:
		return 0


def _clipboardHasText():
	try:
		return bool(_user32.IsClipboardFormatAvailable(_CF_UNICODETEXT))
	except Exception:
		return False


def _countCharacters(text):
	if not text:
		return 0
	# Windows line breaks count as one character, as a user would expect.
	return len(text.replace("\r\n", "\n"))


class _PollTimer(wx.Timer):
	def __init__(self, callback):
		super().__init__()
		self._callback = callback

	def Notify(self):
		try:
			self._callback()
		except Exception:
			log.debugWarning("Clipboard NVDA: poll failed", exc_info=True)


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	# Translators: Script category for Clipboard NVDA commands in the Input Gestures dialog.
	scriptCategory = _("Clipboard NVDA")

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._lastGestureTime = 0.0
		self._lastSequence = _clipboardSequence()
		self._patchSelectionSpeech()
		self._timer = None
		try:
			self._timer = _PollTimer(self._pollClipboard)
			self._timer.Start(_CLIPBOARD_POLL_MS)
		except Exception:
			log.error("Clipboard NVDA: unable to start clipboard monitor", exc_info=True)

	def terminate(self):
		if self._timer is not None:
			try:
				self._timer.Stop()
			except Exception:
				pass
			self._timer = None
		self._unpatchSelectionSpeech()
		super().terminate()

	# ---------- Selection ----------

	def _patchSelectionSpeech(self):
		"""Wrap NVDA's speakSelectionChange so every selection change (editable text,
		browse mode documents, select all, etc.) also reports the character count and plays a cue."""
		self._originals = []
		original = speech.speakSelectionChange
		plugin = self

		def speakSelectionChange(*args, **kwargs):
			result = original(*args, **kwargs)
			try:
				newInfo = args[1] if len(args) > 1 else kwargs.get("newInfo")
				plugin._reportSelection(newInfo)
			except Exception:
				log.debugWarning("Clipboard NVDA: selection report failed", exc_info=True)
			return result

		speakSelectionChange._clipboardNVDAOriginal = original
		targets = [speech]
		try:
			from speech import speech as speechModule
			targets.append(speechModule)
		except ImportError:
			pass
		for module in targets:
			if getattr(module, "speakSelectionChange", None) is original:
				self._originals.append((module, original))
				module.speakSelectionChange = speakSelectionChange

	def _unpatchSelectionSpeech(self):
		for module, original in getattr(self, "_originals", []):
			module.speakSelectionChange = original
		self._originals = []

	def _reportSelection(self, newInfo):
		if newInfo is None:
			return
		try:
			text = newInfo.text
		except Exception:
			return
		count = _countCharacters(text)
		if count <= 0:
			return
		playCue(SOUND_SELECT)
		if count == 1:
			# Translators: Reported when exactly one character is selected.
			ui.message(_("1 character selected"))
		else:
			# Translators: Reported when text is selected; {count} is the number of selected characters.
			ui.message(_("{count} characters selected").format(count=count))

	# ---------- Clipboard gestures ----------

	def _passGesture(self, gesture):
		"""Let the gesture do its normal job. In browse mode documents NVDA handles
		copy itself, so that script is run; otherwise the keys are sent to the application."""
		try:
			focus = api.getFocusObject()
			ti = getattr(focus, "treeInterceptor", None)
			if ti is not None and not getattr(ti, "passThrough", True):
				tiScript = ti.getScript(gesture)
				if tiScript:
					tiScript(gesture)
					return
		except Exception:
			log.debugWarning("Clipboard NVDA: tree interceptor lookup failed", exc_info=True)
		gesture.send()

	def _announce(self, sound, message):
		self._lastGestureTime = time.monotonic()
		playCue(sound)
		ui.message(message)
		# Re-sync shortly afterwards so the clipboard monitor does not repeat the announcement.
		wx.CallLater(int(_GESTURE_SUPPRESS_SECONDS * 1000), self._syncSequence)

	def _syncSequence(self):
		self._lastSequence = _clipboardSequence()

	@script(
		# Translators: Input help description for the copy command.
		description=_("Copies and announces copied with a sound cue"),
		gestures=["kb:control+c", "kb:control+insert"],
	)
	def script_clipboardCopy(self, gesture):
		self._passGesture(gesture)
		# Translators: Announced when text is copied.
		self._announce(SOUND_COPY, _("Copied"))

	@script(
		# Translators: Input help description for the cut command.
		description=_("Cuts and announces cut with a sound cue"),
		gestures=["kb:control+x", "kb:shift+delete"],
	)
	def script_clipboardCut(self, gesture):
		self._passGesture(gesture)
		# Translators: Announced when text is cut.
		self._announce(SOUND_CUT, _("Cut"))

	@script(
		# Translators: Input help description for the paste command.
		description=_("Pastes and announces pasted with a sound cue"),
		gestures=["kb:control+v", "kb:shift+insert"],
	)
	def script_clipboardPaste(self, gesture):
		self._passGesture(gesture)
		# Translators: Announced when text is pasted.
		self._announce(SOUND_PASTE, _("Pasted"))

	# ---------- Clipboard monitor (copies made with menus, mouse, etc.) ----------

	def _pollClipboard(self):
		sequence = _clipboardSequence()
		if sequence == self._lastSequence:
			return
		self._lastSequence = sequence
		if time.monotonic() - self._lastGestureTime < _GESTURE_SUPPRESS_SECONDS:
			return
		if not _clipboardHasText():
			return
		playCue(SOUND_COPY)
		# Translators: Announced when text is copied.
		ui.message(_("Copied"))
