# Rewind: 90-second live demo

**Status: nothing here has been rehearsed.** The app has not been run yet and
Linux is untested. Everything below comes from reading the code. Run it once end
to end before showing it, and change whatever does not match.

## Before you start (not part of the 90 seconds)

    .venv\Scripts\python.exe -m rewind demo

- Start this well ahead and leave it running. It draws 34 made-up moments, reads
  them with OCR and computes visual vectors. The demo uses a new temporary
  folder each time and the visual model is cached inside it, so expect a model
  download on every launch. Do not launch it on stage without a network.
- If the port is busy (a real Rewind is running), add `--port 8750`.
- Allow pop-ups for the timeline page, or Resume's tab may be blocked.
- Keep the internet on: the demo tabs point to `example.com`.
- Close anything private, including the terminal that shows the token link.
- Status should say **Paused**. That is intended: demo mode records nothing. Do
  not press "Resume recording".
- Press **End** so the timeline is at the latest moment, with "Describe it"
  unticked.
- Fallback if description search fails: skip that step, or add `--no-visual` at
  launch and never tick the box.

## Script

| Time | Do | Say |
|---|---|---|
| 0:00 | Show the timeline. | "You saw something an hour ago and now you cannot find it. Rewind is a private, searchable timeline of your desktop. This is made-up data, so nothing of mine is on screen." |
| 0:12 | Press `[` a few times, then `End`. | "Each moment is a screenshot plus its text. The dashed blocks are breaks. I move with the keyboard, including h and l." |
| 0:25 | Press `/`, type `ValueError`, press `Enter`. | "A test failed this afternoon and I want that error. It was only ever pixels on a screen; text recognition on my machine made it searchable." |
| 0:40 | Tick **Describe it**, click the search box, select all, type `an orange cat`, press `Enter`. | "When I remember the picture and not the words, I describe it. A small local model ranks the screenshots." |
| 0:55 | Untick **Describe it**, click the search box, select all, type `boarding`, press `Enter`. | "Now the part I care about most. Here is a boarding pass from earlier." |
| 1:05 | Press `R`, show the list, click **Open these**. | "Resume lists what was recorded at that moment and reopens it. This demo has only a placeholder web address, so it opens example.com, not a real boarding pass. With real recording and the browser extension these are your tabs, plus some files and folders." |
| 1:20 | Return to the timeline tab, point at Pause and Forget. | "Encrypted on disk, served only to this machine, with pause and delete. It is early: built and tried on Windows first, Linux not yet tested." |

The last line says "tried on Windows": only say that after you have run it.
Otherwise say "written on Windows".

## Searches that match the demo data

Plain search wants every word as a substring of a moment's text, title or app.
Counts are worked out from `rewind/demo.py`; OCR mistakes could change them.

| Type | Expected moments |
|---|---|
| `ValueError` | 1: the failing test run |
| `Dijkstra` | 1: the lecture notes |
| `boarding` | 1: the boarding pass (has a tab for Resume) |
| `toaster` | 1: a chat message about a door code |
| `office cat` | 1: Biscuit |
| `snack budget` | 2: the pie chart and a chat message |
| `Pebble` | 3: `rover.py`, a chat message, the slides |

With **Describe it** ticked, try `an orange cat`, `a map with a red route`,
`a sunset over mountains` or `a pie chart`. This ranks and returns up to 24
moments even for nonsense, and the pictures are flat drawings, so check which
one comes first before relying on it.

Only web page moments have tabs. Code, terminal and chat moments, and all demo
files and folders, are empty, so Resume on those says nothing was recorded.

## Compared with OpenRecall and screenpipe

Checked on 27 December 2026. Sources:
[OpenRecall README](https://github.com/openrecall/openrecall),
[its encryption guide](https://github.com/openrecall/openrecall/blob/main/docs/encryption.md),
[screenpipe README](https://github.com/screenpipe/screenpipe),
[screenpipe.com](https://screenpipe.com),
[screenpipe docs](https://docs.screenpipe.com/llms-full.txt) (only the first
100,000 of about 820,000 characters were read).

| | Rewind (from its code, untested) | OpenRecall | screenpipe |
|---|---|---|---|
| Platforms | Windows, Linux (untested) | Windows, macOS, Linux | macOS, Windows, Linux |
| Licence | No licence file yet | AGPLv3 | Source-available; commercial use needs a licence |
| Price | Free to run | Open source | Free tier and paid plans |
| Encryption | AES-256-GCM, built in (timestamps not encrypted) | You encrypt the disk (BitLocker, LUKS, disk image) | "Optional encryption at rest"; optional encrypted sync |
| Search | Text, and description of the picture | OCR text; README says semantic search | Natural language and full text, including audio transcripts |
| Audio | None | Not mentioned in the README | Yes, with transcription |
| Reopen tabs, files, folders | Yes, limited (see below) | Not mentioned in the pages read | Not found in the pages read |

The fair pitch: Rewind is small, encrypts by default and tries to take you back
to your work, not just show it. screenpipe does much more, and both others
support macOS. Say "I did not find a resume feature on their pages", not "they
cannot do it".

## Honest limitations

- Not run or tested yet. Linux code has never run on a real Linux machine.
- Resume does not restore window layout, scroll position, unsaved work or app
  state. Files are found only if their path was on the program's command line.
  Scripts and HTML files are not reopened. Folders mean File Explorer windows on
  Windows and shell working directories on Linux.
- Tabs need the browser extension, written for Chromium-based browsers.
- Exclusions match the focused window's title and app name. Anything sensitive
  visible elsewhere on screen is captured. It is not a guarantee.
- Encryption protects files at rest, not against software running as you. With
  no system keyring, the key is a 0600 file beside the data.
- Idle detection on Linux relies on `xprintidle` (X11), so on Wayland it will
  probably keep recording while you are away (unchanged screens are dropped).
- Windows and X11 capture the primary monitor only.
- Search decrypts records as it goes; speed on a week of history is unmeasured.
- Moments are kept 7 days by default.
- GNOME and KDE Wayland: portal capture code exists but is untested; the README
  still calls it unsupported.
- No macOS, no audio. The pause hotkey is Windows only; Hyprland uses keybinds.
- Each demo run leaves a temporary folder (and likely a keyring entry) behind.

## Likely questions

**Isn't this Microsoft Recall?** The idea is similar. This one is a small local
program you can read, on Windows and (untested) Linux. I have not compared the
two in detail.

**Does anything leave my computer?** The code serves the page on 127.0.0.1 with
a secret token, and OCR and visual search run locally. Models are downloaded on
first use. I have not monitored its network traffic.

**What about passwords and banking?** Password managers, private windows and
titles containing "bank" are skipped by default. That is title matching, so pause
before anything sensitive. The `toaster` search shows the point: whatever is on
screen becomes searchable.

**How much disk and CPU does it use?** Not measured. It checks every 4 seconds,
drops unchanged frames, saves JPEG up to 1600 px wide and deletes after 7 days.

**Why not use screenpipe?** If you want audio, macOS or a mature product, use it.
Rewind is an experiment in going back to what you were doing, with a small
codebase.

**Does it work on Hyprland or Ryoku?** That is the target. There are keybinds,
`grim` capture and a matugen colour template, none tested on a real machine.

**Can Resume run something malicious?** It only uses what was recorded, opens
`http`/`https` links, folders and an allowed list of file types, and shows the
list first. It has not had an outside security review.

**Is it open source?** There is no licence file yet, so not formally.
