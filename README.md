![NVDA Logo](https://www.nvaccess.org/files/nvda/documentation/userGuide/images/nvda.ico)

# soundAlign

Hear where every beep comes from. soundAlign is an NVDA add-on that places progress tones and add-on beeps on the left, center or right, and lets you choose how they sound.

**author:** chai chaimee

**url:** https://github.com/chaichaimee/soundAlign

## Introduction

soundAlign changes the direction and sound of the beeps you hear while using NVDA. Progress bar beeps can sweep from one ear to the other as a task advances, and beeps from add-ons can be placed by their pitch.

The result is that you can tell what is happening by ear: how far a copy has gone, and whether a beep was low, medium or high.

soundAlign works on beep tones only. NVDA’s wave file sounds, such as the error sound, are not changed. Stereo speakers or headphones are needed to hear the direction.

## Hot Keys

**NVDA+Windows+S**

- Single Tap : Open the soundAlign settings
- Double Tap : Turn soundAlign on or off
- Triple Tap : Speak a status summary

You can change this gesture in the NVDA Input Gestures dialog, under the SoundAlign category.

## Features

### Progress Indicator Direction

Choose Left, Center, Right, Left to Right or Right to Left. The default is Left to Right: when you copy a large file, the tone starts in the left ear, moves toward the right ear and rises in pitch as the percentage grows.

For the progress tone to be heard, NVDA’s own progress bar output must include beeps.

### Add-on Beep Direction and Style

Add-on beeps are divided into three pitch groups. Each group has its own direction and sound style. Other NVDA beeps that are not progress bar beeps follow the same groups.

- Low, below 500 Hz: Left by default.
- Medium, from 500 Hz to below 1500 Hz: Center by default.
- High, 1500 Hz and above: Right by default.
- Each style list offers Original beep (the default), Soft glide, Pixel stairs, Pixel hop, Pixel sparkle, Glass stairs, 8-bit game, Power up, Laser zip, Bubble pop, Wood tap, Crystal bell and Robot chirp.
- Beeps made through the Windows beep function by add-ons are handled too.

### Progress Sound Design

These settings shape the progress sound. For example, choose the Crystal bell style and check Rising volume to hear a bell that grows louder as a download nears the end.

- Sound style: the 12 styles listed above, without Original beep. Soft glide is the default.
- Progress tone: Sine (default), Triangle, Sawtooth, Square or Original Tone Beep.
- Fade algorithm: how each sound fades in and out. The choices are Cosine (default), Gaussian, Linear, Exponential, Logarithmic, S-Curve, Sine, Quarter Sine, Half Sine, Square Root, Cubic Root and Quadratic.
- Progress tone and Fade algorithm shape the Soft glide style. The other styles have their own built-in character.
- Original Tone Beep uses NVDA’s own beep and applies direction, master volume and speech ducking to it. Sound style, fade, progress volume, frequency range, reverb, rising volume and the beep interval do not apply.
- Rising volume: starts at a quarter of the set strength and reaches full strength at 100 percent.
- Minimum frequency: 110 to 300 Hz. Maximum frequency: 1200 to 1760 Hz.
- Add reverb to progress tones: adds a soft echo tail. It is off by default.

### Short and Long Tasks

The progress sound adapts to how long a task takes:

1. A new task begins with quick, light ticks.
2. After about four seconds, the sounds become slower, softer and more widely spaced, so a long transfer is less tiring to hear.
3. When a long task reaches 100 percent, a short finishing melody plays.
4. A task that finishes almost at once plays one full sweep.

### Volume Controls

In the two percentage boxes, the arrow keys move in steps of 5, and you can also type an exact value.

- Progress volume: loudness of the progress sound, 50 by default.
- Addon beep volume: loudness of add-on beeps, 100 by default. It is independent of the progress volume.
- Master volume: a slider that further scales the progress sound, 100 by default.

### Spoken Progress

soundAlign can speak messages such as “40% complete” while the progress beeps play.

- Speech announcement interval: every 1, 2, 5 or 10 percent. The default is 10.
- Beep announcement interval: how much progress is needed before the next progress sound, 1, 2, 5 or 10 percent. The default is 5.
- Time-based announcement: set 1 to 60 seconds to also hear the percentage at that pace, or 0 to turn it off.
- Mixed mode (speech + beep): a check box for combining speech and beeps.

### Speech Ducking

The progress sound becomes quieter while NVDA is speaking and returns to normal when speech ends, so it does not compete with Say All. It is on by default, and Duck amount sets how much quieter it gets (50 percent by default).

### Stalled Progress Heartbeat

This option tells you when a task stops moving. It is off by default.

1. Check “Announce a heartbeat when progress stalls”.
2. Set the heartbeat interval from 3 to 60 seconds. The default is 8.
3. If the percentage stops changing for that long, you hear for example “Still working, 45%”.
4. If it has not moved for about 20 seconds, you hear “Operation may be stuck at 45%”.

### Presets

A preset fills in the progress sound settings in one step. The built-in choices are Balanced (recommended), Subtle / quiet and Prominent / clear. “Custom (keep my current settings)” changes nothing. To save your own preset:

1. Adjust the progress sound settings as you like.
2. Type a name in “New preset name”.
3. Press “Save current settings as preset”. The preset is saved at once; if the name already exists, you are asked before it is replaced.
4. Later, pick it from “Progress sound preset”, then press OK or Apply.

### Exclude Add-ons

If an add-on’s beeps should play exactly as its author intended:

1. Open the soundAlign settings.
2. Find the list of add-ons to exclude.
3. Press Space on an add-on to check it. NVDA announces whether it is checked or not checked.
4. Press OK or Apply.

### Direction Override per Add-on

You can keep one add-on’s beeps on a fixed side, whatever their pitch. For example, send all beeps from one download add-on to the right ear.

1. In “Add-on for direction override”, choose the add-on.
2. In “Override direction”, choose Left, Center or Right.
3. Press “Add/update override”.
4. Press OK or Apply.
5. To remove it, select it in “Current direction overrides”, press “Remove selected override”, then press OK or Apply.

### Test All Settings

The Test All Settings button lets you listen before saving. It uses what is currently in the dialog.

1. A low, a medium and a high beep play in their chosen directions and styles.
2. A progress demonstration then runs from 0 to 100 percent.

### Turning On and Off, and Status

Double tap NVDA+Windows+S to hear “SoundAlign on” or “SoundAlign off”. When it is off, beeps play as NVDA and your add-ons produce them. Your choice is remembered.

Pressing OK or Apply in the soundAlign settings turns soundAlign on.

Triple tap to hear whether it is on, how many add-ons are excluded, how many direction overrides exist, and whether audio output is ready.

### Automatic Update Check

soundAlign looks for a new release on GitHub once a day, shortly after NVDA starts. This check does not run for copies installed from the Add-on Store or on secure screens.

1. When a newer version exists, a dialog shows the new and installed versions.
2. Press “Update now” to download it, or “Later” to skip.
3. NVDA’s add-on installer then guides you through installation and restart.
4. If the download is not possible, the releases page opens in your browser.

### Where Settings Are Stored

Your settings are saved in the file ChaiChaimee\soundAlign\soundAlign.json inside your NVDA configuration folder. Settings from earlier file locations are moved there automatically.

## Support Me

If this tool has made your life easier, consider fueling the next update with a small donation.

[![Support me](https://img.shields.io/badge/Donate-Support%20Me-blue?style=for-the-badge&logo=stripe)](https://buy.stripe.com/dRm9AU1xQ3Ds22N6VK1VK01)

Your support means the world. Let's build something great together

© 2027 Chai Chaimee NVDA Add-on Released under GNU GPL
