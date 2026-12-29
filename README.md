# Static Drive

Turn **any type of file** into a video or audio of static, then turn it back into the exact same file.

**Any file works:** images, videos, audio, documents, PDFs, zips, apps and anything else. To store a folder or several files, zip them first.

Runs offline.

## Commands

Run these inside the project folder. Replace `myfile.zip` with your file's name.

```bash
cd "Static Encoder"

# VIDEO
python3 static_video.py encode myfile.jpg
python3 static_video.py decode myfile.jpg.mp4 -o out
python3 static_video.py encode -p password myfile.jpg
python3 static_video.py decode -p password myfile.jpg.mp4 -o out

# AUDIO
python3 static_audio.py encode myfile.jpg
python3 static_audio.py decode myfile.jpg.wav -o out
python3 static_audio.py encode -p password myfile.jpg
python3 static_audio.py decode -p password myfile.jpg.wav -o out

# PHOTO
python3 static_image.py encode myfile.jpg
python3 static_image.py decode myfile.jpg.png -o out
python3 static_image.py encode -p password myfile.jpg
python3 static_image.py decode -p password myfile.jpg.png -o out

# AUDIO EXTRAS
python3 static_audio.py encode --tough note.txt
python3 static_audio.py encode --copies 3 note.txt
python3 static_audio.py decode take1.wav take2.wav -o out

# CHOOSE THE OUTPUT NAME
python3 static_video.py encode myfile.jpg -o static.mp4
python3 static_audio.py encode myfile.jpg -o static.wav
python3 static_image.py encode myfile.jpg -o static.png

# HELP
python3 static_video.py --help
python3 static_audio.py --help
python3 static_image.py --help
```

Decoding will not overwrite a file that already exists. Use a new output folder.

### Audio options

| Option | What it does |
|---|---|
| `--tough` | Survives much more noise. Very slow, so only for tiny files. |
| `--copies 3` | Repeats the data 3 times, so damaged parts can be recovered. |
| `-o name` | Sets the output name (encode) or folder (decode). |

You can decode several noisy recordings together:

```bash
python3 static_audio.py decode take1.wav take2.wav -o out-combined
```

## Passphrase

Use `-p` with your passphrase to encode, and the same one to decode. Put quotes around it if it has spaces or symbols. If you leave out `-p` when decoding an encrypted file, you are asked for it.

```bash
python3 static_video.py encode -p 'my passphrase' myfile.zip
python3 static_video.py decode -p 'my passphrase' myfile.zip.mp4 -o out-video
python3 static_audio.py encode -p 'my passphrase' myfile.zip
```

The browser versions have a passphrase box. A forgotten passphrase cannot be recovered. The default output name still contains your file's name, so use `-o` to hide it.

## Picture mode

Turns any file (video, audio or anything else) into a PNG of colored static. Keep the PNG exactly as it is: send it as a file, and do not screenshot, resize or convert it.

```bash
python3 static_image.py encode -p password clip.mp4
python3 static_image.py decode -p password clip.mp4.png -o out
```

A wrong passphrase shows an error and still writes a file, but it is junk that will not open.

## Setup

- Python 3.8+. No Python packages to install.
- [ffmpeg](https://ffmpeg.org/download.html) for video, and for decoding MP3 or other audio formats. On macOS: `brew install ffmpeg`
- Keep `static_audio.py` and `static_video.py` in the same folder.

## Browser versions (optional)

No install needed. Open the file in a browser.

- `static-drive-video.html`: video
- `static-drive-audio.html`: audio (MP3). Includes the lamejs 1.2.1 encoder (LGPL-3.0, https://github.com/zhuker/lamejs).

## Good to know

- **Output is much bigger than the input.** A Fast mode `.wav` is about 48 times your file's size.
- **Big files are slow.** Audio `.wav` files also top out at an input of about 85 MB.
- **Encryption is optional.** Without a passphrase, anyone with the video or audio can recover your file.
- **Keep another copy.** Using a video site as file storage may break its terms and get your account banned.
- Made with Claude.

## Example

**Used image:**

<img width="395" height="506" alt="images" src="https://github.com/user-attachments/assets/9287762d-626d-4108-a224-70af8b5568d0" />

**Output video:**

https://github.com/user-attachments/assets/c373d237-c455-471c-b346-9d1a5d1c438c

**Output Audio:**

[balls.jpeg.wav](https://github.com/user-attachments/files/36947076/balls.jpeg.wav)


## Signature

- RSA key **20D11F7BF1281F4A14FC5AE72A0A42667FDF5FAC**
- The **signature.asc** can be found as a release to verify the signature
