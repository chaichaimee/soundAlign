# soundUtils.py

import threading
import queue
import math
import time
import array
import collections
import nvwave
import config
from logHandler import log

LEFT = 0
CENTER = 1
RIGHT = 2
LEFT_TO_RIGHT = 3
RIGHT_TO_LEFT = 4


def fraction_to_gain(fraction):
	"""
	Maps a 0.0-1.0 volume fraction to an audio gain using a square-law
	curve instead of using the fraction directly as a linear amplitude
	multiplier. Human loudness perception is much closer to logarithmic
	than linear: a straight linear multiplier barely changes perceived
	loudness across the top half of the range and barely attenuates
	anything in the bottom half either -- e.g. 50% sounding almost as
	loud as 80%, and 20% still sounding loud, is exactly what a linear
	multiplier produces. Squaring the fraction (a standard, simple
	approximation of a perceptual/audio-taper curve) makes each step of
	the control correspond much more evenly to a step in perceived
	loudness.
	"""
	fraction = max(0.0, min(1.0, fraction))
	return fraction * fraction

# SoundAlign only handles sounds played via tones.beep now (addon beeps and
# the progress indicator). Wave-file cues (NVDA's built-in error/start/exit/
# browse-focus-mode sounds) are intentionally not handled at all -- panning
# those required intercepting nvwave.playWaveFile and re-rendering the audio
# separately, which proved unreliable across multiple attempts. Keeping
# scope to tones.beep keeps this add-on simple and reliable.
PROGRESS_INDICATOR = "progress_indicator"
ADDON_BEEP = "addon_beep"

TONE_SINE = [1.0]
TONE_TRIANGLE = [1.0, 0.0, 1/9, 0.0, 1/25, 0.0, 1/49]
TONE_SAWTOOTH = [1.0, 1/2, 1/3, 1/4, 1/5, 1/6, 1/7]
TONE_SQUARE = [1.0, 0, 1/3, 0, 1/5, 0, 1/7, 0, 1/9, 0, 1/11]

SAMPLE_RATE = 44100
CHANNELS = 2
SAMPLE_WIDTH = 2
PAN_BOOST_FACTOR = 1.0

# --- Progress-tone engine ---------------------------------------------
# This has gone through several designs:
#  1. Discrete chunks per NVDA beep event -> audible clicks at every
#     chunk boundary.
#  2. One continuous background generator, gliding frequency/pan/
#     amplitude toward the latest target -> click-free, and sweeps
#     nicely for short operations, but for anything that keeps running
#     for a while (e.g. converting a large video) it becomes one
#     unbroken drone, which is fatiguing to listen to.
#  3. A continuous/discrete hybrid that switched to ticking after a
#     fixed number of seconds -> the threshold was measured per audio
#     session, but a session gets torn down and restarted on every gap
#     between real progress updates longer than the inactivity timeout,
#     so for operations with naturally sparse updates the "how long has
#     this been running" clock kept resetting and the continuous mode
#     never actually handed off -- plus every one of those restarts
#     replayed the "sweep from the start" behaviour, which sounded
#     chaotic and repetitive over a long operation.
#
# This is the current design: every progress update renders and queues one
# self-contained sound that glides from the previous position to the new one,
# so nothing plays between updates. Two profiles exist. A short operation gets
# quick, light ticks. An operation running longer than _LONG_TASK_SECONDS (a
# large copy or transfer) gets slower, quieter, rounder swells spaced further
# apart, and a soft two-note finish.
_PROFILES = {
	# name: (seconds, minimum spacing, gain, attack fraction, decay fraction)
	"short": (0.15, 0.15, 1.0, 0.2, 0.4),
	"long": (0.34, 0.6, 0.65, 0.35, 0.5),
}
_LONG_TASK_SECONDS = 4.0
# Sparse updates of a large file must not restart the sweep, so only a falling
# percentage, a finished task or a very long silence starts a new task.
_TASK_RESET_GAP = 120.0
# A task finishing within this time gets one full sweep instead of a blip.
_SHORT_OPERATION_SECONDS = 1.5
_SHORT_SWEEP_TICK_SECONDS = 0.45
# Maximum arrival-time difference between the ears, used to widen the panning.
_EAR_DELAY_SECONDS = 0.00045
_FINISH_NOTES = (880.0, 1318.5)


# name: (wave, pulse duty, note ratios, loudness, decay shape, pitch bend over one note)
_VOICES = {
	"pixel_stairs": ("pulse", 0.5, (1,), 0.45, "step", 1.0),
	"pixel_hop": ("pulse", 0.125, (1, 2), 0.45, "step", 1.0),
	"pixel_sparkle": ("pulse", 0.25, (1, 1.25992, 1.49831, 2), 0.45, "step", 1.0),
	"glass_stairs": ("glass", 0.5, (1,), 1.0, "flat", 1.0),
	"game_8bit": ("duo", 0.25, (1, 1.49831, 2), 0.5, "step", 1.0),
	"power_up": ("pulse", 0.5, (0.5, 0.62996, 0.74915, 1, 1.25992, 1.49831), 0.4, "step", 1.0),
	"laser_zip": ("pulse", 0.25, (2,), 0.45, "flat", 0.35),
	"bubble_pop": ("sine", 0.5, (0.75, 1.25), 0.9, "flat", 1.8),
	"wood_tap": ("wood", 0.5, (1, 1), 1.0, "pluck", 1.0),
	"crystal_bell": ("bell", 0.5, (2,), 0.9, "pluck", 1.0),
	"robot_chirp": ("pulse", 0.5, (1, 1.5, 0.75, 1.5, 1), 0.4, "flat", 1.0),
}
PROGRESS_STYLES = ("glide",) + tuple(_VOICES)
# Three octaves of a major pentatonic scale, so every step sounds higher and consonant.
_SCALE = tuple(
	261.63 * 2 ** (octave + step / 12.0) for octave in range(3) for step in (0, 2, 4, 7, 9)
) + (261.63 * 8,)
_PIXEL_FINISH = (523.25, 783.99, 659.26, 1046.5, 1318.5, 1567.98)
_GLASS_FINISH = (783.99, 1174.66, 1567.98)
# Volume at 0 percent when rising volume is on, as a share of the set volume.
_RISING_FLOOR = 0.25
# Ducking is applied while a block is being fed, so speech that starts after a
# sound was rendered still lowers it. Small chunks with a short lead keep that
# reaction fast without underruns.
_FEED_CHUNK_FRAMES = SAMPLE_RATE // 50
_FEED_LEAD_SECONDS = 0.06
# Ducking ends by itself if NVDA never reports the end of speech.
_DUCK_TIMEOUT = 15.0


def pan_gains(pan):
	# Equal-power law: loudness stays steady while the sound crosses the center.
	angle = max(0.0, min(1.0, pan)) * math.pi / 2
	return math.cos(angle), math.sin(angle)


# Short delay-line length used for the optional progress-tone reverb
# effect. Longer than a single tick by a wide margin so the buffer never
# wraps around within one.
_DELAY_SECONDS = 0.15
_DELAY_FEEDBACK = 0.20
_DELAY_MIX = 0.24

# How long the feeder thread lets wave_player sit idle (no ticks fed) before
# releasing the underlying WASAPI stream and letting it be recreated lazily
# on next use. Holding one nvwave.WavePlayer open for the entire NVDA
# session -- as this add-on previously did -- starves other concurrent
# users of the same output device on setups with a limited number of
# concurrent stream slots (common on virtualized/RDP audio drivers), which
# was observed to silently suppress tones.beep() calls made by other
# add-ons while SoundAlign was loaded, even though SoundAlign itself
# wasn't actively playing anything at the time.
_IDLE_RELEASE_SECONDS = 5.0


class SoundProcessor:

	def __init__(self, global_plugin):
		self.global_plugin = global_plugin
		self.wave_player = None
		self.is_running = False
		self.volume = 0.5
		self.master_volume = 1.0
		self.style = "glide"
		self.rising_volume = False
		self._duckGain = 1.0
		self._playEnd = 0.0
		# Styled add-on beeps waiting to be rendered; old ones drop in a flood.
		self._beepPending = collections.deque(maxlen=4)
		self._duckUntil = 0.0
		self.fade_algorithm = "cosine"
		self.harmonics = TONE_SINE
		self.min_frequency = 110
		self.max_frequency = 1760
		self.reverb_enabled = False
		self._lock = threading.RLock()

		# State for the optional progress-tone reverb delay line.
		delayLen = max(1, int(SAMPLE_RATE * _DELAY_SECONDS))
		self._delay_buffer_left = array.array('h', [0] * delayLen)
		self._delay_buffer_right = array.array('h', [0] * delayLen)
		self._delay_pos = 0

		# Progress-tick engine state. play_progress_sound() just records
		# the latest target and wakes the worker thread; the worker
		# renders and queues one tick per wake-up, then goes back to
		# waiting. A separate FEEDER thread drains the render queue into
		# wave_player.feed() (see _progress_feeder_loop) so a momentarily
		# slow render can't directly stall audio timing.
		self._progress_lock = threading.Lock()
		self._progress_pending = None
		self._progress_last_frequency = None
		self._progress_last_pan = 0.5
		self._progress_last_event_time = 0.0
		self._progress_last_submit_time = 0.0
		self._progress_last_percent = None
		self._progress_task_start_time = 0.0
		self._progress_worker_thread = None
		self._progress_feeder_thread = None
		self._progress_wake = threading.Event()
		# Kept deliberately short: this is a lookahead cushion for smoothing
		# out normal playback timing, not a buffer for queuing up a
		# backlog of ticks from a burst of many quick operations. A deep
		# queue there just means the audio keeps playing minutes' worth of
		# stale, no-longer-relevant ticks after a batch job has already
		# moved on.
		self._progress_queue = queue.Queue(maxsize=8)

		# wave_player is created lazily on first actual use (see
		# _ensure_wave_player) and released again after a period of
		# inactivity (see _IDLE_RELEASE_SECONDS / _progress_feeder_loop)
		# rather than being opened once here and held for the entire NVDA
		# session. is_running reflects whether this SoundProcessor is
		# available for use at all, independent of whether the device
		# happens to be open at this exact moment.
		self.is_running = True

	def _ensure_wave_player(self):
		# NVDA's own audio player (WASAPI-based), the exact same class
		# tones.py itself uses to play tones.beep. Earlier revisions of
		# this add-on opened a completely separate PyAudio/pyaudiowpatch
		# WASAPI stream running in parallel to NVDA's own audio engine --
		# that redundant second audio path is what caused the persistent
		# crackling, unpanned playback and doubled-sound bugs. Routing
		# through nvwave.WavePlayer instead means SoundAlign's synthesized
		# tones share the exact same, already battle-tested audio output
		# mechanism NVDA itself relies on for everything else, with no
		# separate/competing audio session.
		with self._lock:
			if self.wave_player:
				return self.wave_player
			try:
				try:
					outputDevice = config.conf["audio"]["outputDevice"]
				except KeyError:
					# Older NVDA config layout.
					outputDevice = config.conf["speech"]["outputDevice"]
				self.wave_player = nvwave.WavePlayer(
					channels=CHANNELS,
					samplesPerSec=SAMPLE_RATE,
					bitsPerSample=SAMPLE_WIDTH * 8,
					outputDevice=outputDevice,
					wantDucking=False,
				)
			except Exception as e:
				log.error(f"SoundProcessor: nvwave.WavePlayer init failed: {e}")
				self.wave_player = None
			return self.wave_player

	def stop(self):
		self.is_running = False
		self._progress_wake.set()

		try:
			self._progress_queue.put_nowait(None)
		except queue.Full:
			pass

		workerThread = self._progress_worker_thread
		if workerThread and workerThread.is_alive():
			workerThread.join(timeout=2.0)

		feederThread = self._progress_feeder_thread
		if feederThread and feederThread.is_alive():
			feederThread.join(timeout=2.0)

		with self._lock:
			if self.wave_player:
				try:
					self.wave_player.stop()
				except Exception as e:
					log.debug(f"SoundProcessor: WavePlayer stop error: {e}")
				# Matches nvwave/tones.py's own cleanup pattern: drop the
				# reference so WavePlayer.__del__ releases the underlying
				# WASAPI session.
				self.wave_player = None

	# NOTE: an object-value text-parsing percent lookup (keyed by id(obj))
	# used to live here and be tried before falling back to decoding the
	# hz NVDA itself passed to tones.beep. It was removed: id() can be
	# reused by an unrelated, later object once the original is garbage
	# collected, which could silently return a stale/wrong percent for a
	# completely different progress operation -- producing exactly the
	# non-monotonic, "jumps backward" pan behaviour reported. Decoding
	# straight from NVDA's own hz (see GlobalPlugin.safeBeep) is simpler
	# and doesn't have this failure mode.

	def play_progress_sound(self, percent, direction, profile=None):
		"""
		Records the latest target frequency/pan and wakes the tick
		worker; cheap and non-blocking; safe to call directly from
		safeBeep regardless of which thread that runs on. See
		_progress_worker_loop for the actual rendering.
		"""
		# wave_player is opened lazily on first actual use, not eagerly
		# here -- so its absence at this point isn't itself a reason to
		# bail out. is_running is the real kill-switch (set False once by
		# stop() and never reopened).
		if not self.is_running:
			return

		frequency = self.min_frequency + (self.max_frequency - self.min_frequency) * (percent / 100.0)

		if direction == LEFT_TO_RIGHT:
			pan = percent / 100.0
			beginPan = 0.0
		elif direction == RIGHT_TO_LEFT:
			pan = 1.0 - (percent / 100.0)
			beginPan = 1.0
		elif direction == LEFT:
			pan = 0.0
			beginPan = 0.0
		elif direction == RIGHT:
			pan = 1.0
			beginPan = 1.0
		else:
			pan = 0.5
			beginPan = 0.5

		now = time.monotonic()
		with self._progress_lock:
			lastPercent = self._progress_last_percent
			isNewTask = (
				lastPercent is None
				or percent < lastPercent
				or lastPercent >= 100
				or now - self._progress_last_event_time > _TASK_RESET_GAP
			)
			if isNewTask:
				# The first report of a fast copy is often well underway, so the
				# sweep still begins at the true start of the direction.
				self._progress_last_frequency = self.min_frequency
				self._progress_last_pan = beginPan
				self._progress_task_start_time = now
				self._progress_last_submit_time = 0.0
			self._progress_last_percent = percent
			self._progress_last_event_time = now

			taskElapsed = now - self._progress_task_start_time
			if profile is None:
				profile = "long" if taskElapsed >= _LONG_TASK_SECONDS else "short"
			isFinished = percent >= 100
			if not isFinished and now - self._progress_last_submit_time < _PROFILES[profile][1]:
				# Folded into the next sound, which glides from the last one heard.
				return

			isQuickCompletion = isFinished and taskElapsed < _SHORT_OPERATION_SECONDS
			if isQuickCompletion:
				self._progress_last_frequency = self.min_frequency
				self._progress_last_pan = beginPan
			self._progress_pending = (frequency, pan, profile, isQuickCompletion, isFinished, percent)
			self._progress_last_submit_time = now

		self._ensure_progress_worker()
		self._progress_wake.set()

	def play_addon_beep(self, style, frequency, length, pan, volume):
		"""
		Plays one add-on beep in a sound style, keeping the caller's pitch so
		different beeps stay distinguishable. Returns False if audio is stopped.
		"""
		if not self.is_running or style not in PROGRESS_STYLES:
			return False
		self._beepPending.append((style, frequency, length, pan, volume))
		self._ensure_progress_worker()
		self._progress_wake.set()
		return True

	def _render_addon_beep(self, style, frequency, length, pan, volume):
		seconds = max(0.06, min(1.0, length / 1000.0))
		if style == "glide":
			return self._render_progress_tick(
				frequency * 0.8, frequency, pan, pan, seconds, 1.0, 0.2, 0.4, volume
			)
		ratios = _VOICES[style][2]
		notes = tuple(min(8000.0, frequency * ratio) for ratio in ratios)
		seconds = max(seconds, 0.035 * len(notes))
		return self._render_notes(style, notes, seconds, pan, pan, 1.0, volume)

	def _ensure_progress_worker(self):
		with self._lock:
			if not self._progress_worker_thread or not self._progress_worker_thread.is_alive():
				self._progress_worker_thread = threading.Thread(
					target=self._progress_worker_loop, daemon=True
				)
				self._progress_worker_thread.start()

			if not self._progress_feeder_thread or not self._progress_feeder_thread.is_alive():
				self._progress_feeder_thread = threading.Thread(
					target=self._progress_feeder_loop, daemon=True
				)
				self._progress_feeder_thread.start()

	def _progress_feeder_loop(self):
		"""
		Drains queued, pre-rendered ticks into wave_player.feed(). Kept
		completely separate from rendering so that a momentarily slow
		render (GIL contention, a heavier waveform, etc.) doesn't directly
		stall the feed timing.

		Also owns the wave_player's lazy-open/idle-release lifecycle: the
		device is opened here on first actual tick and released again
		after _IDLE_RELEASE_SECONDS of nothing to feed, rather than being
		held open for the entire NVDA session regardless of use.
		"""
		lastFeedTime = time.monotonic()
		while self.is_running:
			try:
				data = self._progress_queue.get(timeout=0.5)
			except queue.Empty:
				if self.wave_player and (time.monotonic() - lastFeedTime) >= _IDLE_RELEASE_SECONDS:
					with self._lock:
						if self.wave_player:
							try:
								self.wave_player.stop()
							except Exception as e:
								log.debug(f"SoundProcessor: WavePlayer idle-release stop error: {e}")
							self.wave_player = None
				continue
			if data is None:
				continue
			player = self._ensure_wave_player()
			if not player:
				continue
			try:
				self._feed_paced(player, *data)
				lastFeedTime = time.monotonic()
			except Exception as e:
				log.error(f"SoundProcessor: feed error: {e}")
				with self._lock:
					self.wave_player = None
				break

	def _feed_paced(self, player, data, duckable):
		samples = array.array('h')
		samples.frombytes(data)
		chunkLength = _FEED_CHUNK_FRAMES * CHANNELS
		gain = self.current_duck_gain() if duckable else 1.0
		for start in range(0, len(samples), chunkLength):
			wait = self._playEnd - time.monotonic() - _FEED_LEAD_SECONDS
			if wait > 0:
				time.sleep(wait)
			if not self.is_running:
				return
			chunk = samples[start:start + chunkLength]
			target = self.current_duck_gain() if duckable else 1.0
			if gain != 1.0 or target != 1.0:
				# Ramp between gains so a change never clicks.
				step = (target - gain) / len(chunk)
				chunk = array.array('h', [int(value * (gain + step * i)) for i, value in enumerate(chunk)])
			gain = target
			player.feed(chunk.tobytes())
			seconds = len(chunk) / (CHANNELS * SAMPLE_RATE)
			self._playEnd = max(self._playEnd, time.monotonic()) + seconds

	def _progress_worker_loop(self):
		"""
		Sleeps until play_progress_sound() signals a new target, then
		renders and queues exactly one tick for it and goes back to
		sleep. There is no per-block looping or timeout/"is this
		finished" logic here at all -- each tick is a short, complete,
		self-fading sound on its own, so there's nothing left open that
		would need to be wrapped up later.
		"""
		while self.is_running:
			triggered = self._progress_wake.wait(timeout=0.5)
			if not self.is_running:
				break
			if not triggered:
				continue
			self._progress_wake.clear()

			while self._beepPending and self.is_running:
				try:
					if not self._enqueue(self._render_addon_beep(*self._beepPending.popleft()), duckable=False):
						break
				except Exception as e:
					log.error(f"SoundProcessor: add-on beep render error: {e}")

			with self._progress_lock:
				pending = self._progress_pending
				self._progress_pending = None
				startFrequency = self._progress_last_frequency
				startPan = self._progress_last_pan

			if pending is None:
				continue

			targetFrequency, targetPan, profile, isQuickCompletion, isFinished, percent = pending
			seconds, _spacing, gain, attack, decay = _PROFILES[profile]
			if isQuickCompletion:
				seconds = _SHORT_SWEEP_TICK_SECONDS
			if self.rising_volume:
				gain *= _RISING_FLOOR + (1 - _RISING_FLOOR) * percent / 100.0
			style = self.style
			if style == "glide" or style not in PROGRESS_STYLES:
				tick = self._render_progress_tick(
					startFrequency, targetFrequency, startPan, targetPan, seconds, gain, attack, decay
				)
				if isFinished and profile == "long":
					for note in _FINISH_NOTES:
						tick += self._render_progress_tick(
							note, note, targetPan, targetPan, 0.18, gain, 0.2, 0.6
						)
			else:
				tick = self._render_notes(
					style, self._style_notes(style, percent, isQuickCompletion), seconds, startPan, targetPan, gain
				)
				if isFinished and profile == "long":
					finish = _PIXEL_FINISH if _VOICES[style][0] in ("pulse", "duo") else _GLASS_FINISH
					tick += self._render_notes(style, finish, 0.075 * len(finish), targetPan, targetPan, gain)
			if self.reverb_enabled:
				tick = self._add_reverb_tail(tick)
			if not self._enqueue(tick):
				break

			with self._progress_lock:
				self._progress_last_frequency = targetFrequency
				self._progress_last_pan = targetPan

	def _render_progress_tick(self, startFrequency, endFrequency, startPan, endPan,
			tickSeconds, gain, attackFraction, decayFraction, fixedVolume=None):
		"""
		One self-fading sound. Frequency and pan glide over the whole length with
		an eased curve, the phase is integrated per sample, and the far ear gets
		a slightly delayed copy.
		"""
		numSamples = max(2, int(SAMPLE_RATE * tickSeconds))
		attackSamples = max(1, int(numSamples * attackFraction))
		decaySamples = max(1, int(numSamples * decayFraction))
		volume = fraction_to_gain(self.volume) * fraction_to_gain(self.master_volume) * gain
		if fixedVolume is not None:
			volume = fixedVolume
		harmonics = self.harmonics
		twoPi = 2 * math.pi
		phase = 0.0
		stereo = array.array('h')
		for i in range(numSamples):
			position = i / (numSamples - 1)
			eased = position * position * (3 - 2 * position)
			frequency = startFrequency + (endFrequency - startFrequency) * eased
			pan = startPan + (endPan - startPan) * eased
			phase += twoPi * frequency / SAMPLE_RATE
			if i < attackSamples:
				amplitude = self._fade_curve(i / attackSamples)
			elif i >= numSamples - decaySamples:
				amplitude = self._fade_curve((numSamples - 1 - i) / decaySamples)
			else:
				amplitude = 1.0
			side = 2 * pan - 1
			for channelGain, delay in zip(pan_gains(pan), (max(0.0, side), max(0.0, -side))):
				channelPhase = phase - twoPi * frequency * _EAR_DELAY_SECONDS * delay
				value = 0.0
				for idx, amp in enumerate(harmonics):
					value += amp * math.sin(channelPhase * (idx + 1))
				value = max(min(value, 1.0), -1.0)
				stereo.append(int(value * 32767 * volume * amplitude * channelGain))
		return stereo

	def duck(self, gain):
		self._duckGain = gain
		self._duckUntil = time.monotonic() + _DUCK_TIMEOUT

	def unduck(self):
		self._duckUntil = 0.0

	def current_duck_gain(self):
		return self._duckGain if time.monotonic() < self._duckUntil else 1.0

	def _style_notes(self, style, percent, isFullSweep):
		step = int(round(percent / 100.0 * (len(_SCALE) - 1)))
		note = _SCALE[step]
		if isFullSweep:
			return _SCALE[0:step + 1:3]
		return tuple(note * ratio for ratio in _VOICES[style][2])

	def _render_notes(self, style, notes, seconds, startPan, endPan, gain, fixedVolume=None):
		"""
		A run of separate notes shaped by the style's entry in _VOICES.
		"""
		wave, duty, _ratios, level, shape, bend = _VOICES[style]
		volume = fraction_to_gain(self.volume) * fraction_to_gain(self.master_volume)
		volume *= gain * level
		if fixedVolume is not None:
			# Add-on beeps follow their own volume setting, not the progress one.
			volume = fixedVolume * level
		noteSamples = max(2, int(SAMPLE_RATE * seconds / len(notes)))
		noteSeconds = noteSamples / SAMPLE_RATE
		attack = int(SAMPLE_RATE * 0.003)
		release = max(1, min(noteSamples // 3, int(SAMPLE_RATE * 0.012)))
		total = noteSamples * len(notes)
		stereo = array.array('h')
		for index, frequency in enumerate(notes):
			for i in range(noteSamples):
				pan = startPan + (endPan - startPan) * (index * noteSamples + i) / total
				side = 2 * pan - 1
				position = i / noteSamples
				envelope = min(1.0, i / attack, (noteSamples - 1 - i) / release)
				if shape == "pluck":
					envelope *= math.exp(-4 * position)
				elif shape == "step":
					envelope *= math.ceil((1.0 - 0.6 * position) * 8) / 8.0
				else:
					envelope *= 1.0 - 0.6 * position
				for channelGain, delay in zip(pan_gains(pan), (max(0.0, side), max(0.0, -side))):
					moment = i / SAMPLE_RATE - _EAR_DELAY_SECONDS * delay
					cycles = frequency * (moment + (bend - 1) * moment * moment / (2 * noteSeconds))
					value = self._wave_value(wave, duty, cycles)
					stereo.append(int(value * 32767 * volume * envelope * channelGain))
		return stereo

	def _wave_value(self, wave, duty, cycles):
		angle = 2 * math.pi * cycles
		if wave == "pulse":
			return 1.0 if cycles % 1.0 < duty else -1.0
		if wave == "duo":
			# Pulse lead over a triangle bass one octave down.
			lead = 1.0 if cycles % 1.0 < duty else -1.0
			bass = 4 * abs((cycles / 2) % 1.0 - 0.5) - 1
			return 0.55 * lead + 0.45 * bass
		if wave == "glass":
			return 0.75 * math.sin(angle) + 0.25 * math.sin(2 * angle)
		if wave == "wood":
			return 0.8 * math.sin(angle) + 0.2 * math.sin(3 * angle)
		if wave == "bell":
			return 0.7 * math.sin(angle) + 0.3 * math.sin(2.76 * angle)
		return math.sin(angle)

	def _add_reverb_tail(self, stereo):
		delayLen = len(self._delay_buffer_left)
		self._delay_buffer_left = array.array('h', [0] * delayLen)
		self._delay_buffer_right = array.array('h', [0] * delayLen)
		self._delay_pos = 0
		return self._apply_delay_reverb(stereo + array.array('h', [0] * (delayLen * CHANNELS)))

	def _enqueue(self, block, duckable=True):
		if not self.is_running:
			return False
		try:
			# Blocks (briefly) if the lookahead cushion is already full,
			# which is fine -- it just means generation is running ahead
			# of playback exactly as intended, and naturally paces itself
			# back down to real-time.
			self._progress_queue.put((block.tobytes(), duckable), timeout=1.0)
			return True
		except queue.Full:
			log.debug("SoundProcessor: progress queue full, dropping a block")
			return True
		except Exception as e:
			log.error(f"SoundProcessor: enqueue error: {e}")
			return False

	def _apply_delay_reverb(self, stereo_samples):
		"""
		A small feedback delay line mixed back into the signal, giving the
		progress tone a soft reverb "tail". The delay buffer persists
		across blocks so the tail continues to build naturally over the
		whole continuous stream.
		"""
		delayLen = len(self._delay_buffer_left)
		if delayLen == 0:
			return stereo_samples

		out = array.array('h', stereo_samples)
		frameCount = len(out) // 2

		for n in range(frameCount):
			li = n * 2
			ri = li + 1
			idx = self._delay_pos % delayLen

			delayedLeft = self._delay_buffer_left[idx]
			delayedRight = self._delay_buffer_right[idx]

			newLeft = out[li] + delayedLeft * _DELAY_MIX
			newRight = out[ri] + delayedRight * _DELAY_MIX

			self._delay_buffer_left[idx] = int(max(-32768, min(32767, out[li] + delayedLeft * _DELAY_FEEDBACK)))
			self._delay_buffer_right[idx] = int(max(-32768, min(32767, out[ri] + delayedRight * _DELAY_FEEDBACK)))

			out[li] = int(max(-32768, min(32767, newLeft)))
			out[ri] = int(max(-32768, min(32767, newRight)))

			self._delay_pos += 1

		return out

	def _fade_curve(self, t):
		"""
		Maps a 0-1 progress fraction to a 0-1 amplitude using the selected
		fade_algorithm shape. Used to shape each progress tick's
		attack/decay envelope (see _render_progress_tick).
		"""
		t = max(0.0, min(1.0, t))
		algo = self.fade_algorithm

		if algo == "cosine":
			return 0.5 * (1 - math.cos(math.pi * t))
		elif algo == "gaussian":
			return math.exp(-((t - 1) ** 2) / (2 * (1 / 3) ** 2))
		elif algo == "linear":
			return t
		elif algo == "exponential":
			return 1 - math.exp(-5 * t)
		elif algo == "logarithmic":
			return math.log(1 + 9 * t) / math.log(10)
		elif algo == "s_curve":
			return 1 / (1 + math.exp(-12 * (t - 0.5)))
		elif algo in ("sine", "quarter_sine"):
			return math.sin(math.pi * t / 2)
		elif algo == "half_sine":
			return (1 - math.cos(math.pi * t)) / 2
		elif algo == "square_root":
			return math.sqrt(t)
		elif algo == "cubic_root":
			return t ** (1 / 3)
		elif algo == "quadratic":
			return t ** 2
		return t
