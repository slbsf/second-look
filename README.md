# Second Look

Tools for people who collect videos filmed by witnesses and have to check them: small
archives, human rights groups, local newsrooms.

Everything runs on your own computer. No video, picture or name is sent anywhere.

**This is an early version (0.1).** The parts below work and have tests. The parts under
[Planned](#planned) do not exist yet. No part decides whether a video is real. The tools
only show where to look, and a person decides.

## What works today

| Command | What it does |
| --- | --- |
| `footage add` | Keeps the original file untouched, with its SHA-256, its source and the date you give |
| `footage verify` | Reads every stored file again and names each one that has changed or is missing |
| `footage find` | Looks for copies of a video in your collection, even if they are cut, resized, mirrored, framed or under a caption, and says which seconds match |
| `footage compare` | Compares two videos directly |
| `footage rank` | Sorts copies of the same footage by real picture detail, length, sound and added logos |
| `footage describe` | Says whether the camera is fixed or moving, where logos or captions were laid on top, whether there is a closing card, what kind of sound there is and when it suddenly gets loud |
| `footage describe --read ukr+rus+eng` | Also reads the writing on the screen and lists accounts, web addresses and towns named there |
| `footage places` | Finds towns named in a caption in Ukrainian, Russian or English, in any grammatical case |

Add `--json` before the command to get the result in a form other programs can read.

## Install

You need Python 3.11 or newer and [ffmpeg](https://ffmpeg.org/) 5.1 or newer. To read writing on the
screen you also need [Tesseract](https://tesseract-ocr.github.io/) with the languages you
want.

```
# Debian or Ubuntu
sudo apt install ffmpeg tesseract-ocr tesseract-ocr-ukr tesseract-ocr-rus
# macOS
brew install ffmpeg tesseract tesseract-lang
```

Then, in the folder with this file:

```
pip install .
```

## Use

```
footage add interview.mp4 --source https://example.org/post/1 --published 2024-05-31
footage find new-video.mp4
footage describe new-video.mp4 --read ukr+eng
footage rank copy1.mp4 copy2.mp4 copy3.mp4
footage places "Ранок у Білій Церкві"
```

A search answers like this:

```
same footage  4f1c2ab09d31  interview.mp4
    published 2024-05-31  (earliest date among these)
    source   https://example.org/post/1
    picture  0:00.0-0:05.0 = 0:04.0-0:09.0 there, 100% of frames match
    sound    0:00.0-0:04.9 = 0:04.0-0:08.9 there, 91% alike
```

The answers mean:

* **same file**: the two files are equal, byte for byte.
* **same footage**: the picture matches, and so does the movement in it or the sound.
* **possible copy**: the picture matches but the movement does not. Often this is one fixed
  camera at two different times, or a video in which nearly nothing moves.
* **same sound**: only the sound matches.
* **no match**: nothing was found. This is not proof that no copy exists.

### Your collection

A collection is an ordinary folder. You can read it without this program:

```
originals/4f/4f1c...e0.mp4   the file exactly as it came in
records/4f1c...e0.json       where it came from and what is inside
fingerprints/4f1c...e0.npz   used to find copies, can always be made again
```

`footage manifest | (cd collection && sha256sum -c)` checks the files with a standard tool.

The date after `--published` is what you typed in. "Earliest date" only means the earliest
one in your collection.

## How well it works

These numbers come from small tests during development. They are not a measured error rate
for real witness videos. That study is planned.

* **Copies.** 11 public sample videos were changed in 7 ways each: made smaller, cut, framed,
  mirrored, cropped, captioned, saved in another format. 76 of the 77 copies were found as
  "same footage" and one as "possible copy". There was no match between unrelated videos.
* **Sound.** On an hour of clean recorded speech and an hour and a half of music, 99% and 98%
  of the time was named correctly. The louder the noise that is mixed in, the more of it is
  called "even noise". Street recordings have not been tested yet.
* **Places.** Of 53 test captions, 50 gave exactly the right towns. In the other three the
  town was found but marked as unsure. We wrote these captions ourselves, so real ones
  will do worse.

Known limits:

* A copy is often missed if the picture sits inside a blurred copy of itself, if more than
  about a tenth of its width and height was cut away, or if it is turned by a few degrees.
* `find` compares with every stored video one after another. That is fine for some thousands
  of videos and slow for more.
* With a fixed camera, logos cannot be told from the scene.
* `rank` measures detail, not age. The best-looking copy need not be the first one.
* Reading the writing on the screen misses small and pale letters and sometimes loses a few.
* A town in a caption is a claim by whoever wrote it, not a finding about the video.

## Planned

* Blur faces and license plates in a copy, and keep the original encrypted.
* Collect clues about place and time from speech, signs and buildings, each with the frame it
  came from, for a person to accept or reject.
* Look for content credentials and signs of editing or AI generation, as reasons to look
  closer and never as a verdict.
* Tell apart security cameras, dashcams, phones and studios with an open image model that
  runs on your own computer.
* Keep a log of every step and every decision, which can be exported with the video.
* A simple screen for people who do not use a command line.
* A published study of how often all this is wrong.

## Safety

Files from strangers can be traps. A text file named `.mp4` can make ffmpeg open web
addresses or other files on your computer. This program allows ffmpeg to open only the one
file it was given, and only real video formats. There is a test for that. It is still wise to
work with unknown files on a computer that holds nothing else of value.

The program does not hide who you are, and it does not encrypt your collection yet.

## Working on the code

```
pip install -e ".[test]"
pytest
```

The tests make their own videos. No footage of real people is in this repository, and
please do not add any to an issue or a pull request.

A large part of this code was written with an AI coding assistant. Please read it as
critically as you would read anyone's.

## Licence

The code is under the [MIT licence](LICENSE). The place names come from
[GeoNames](https://www.geonames.org/) under CC BY 4.0, see
[the note next to the data](src/footage/data/README.md).

The way sound is compared follows J. Haitsma and T. Kalker, "A Highly Robust Audio
Fingerprinting System", 2002.
