# Static Drive

Turn **any type of file** into a video or audio of static, then turn it back into the exact same file.

**Any file works:** images, videos, audio, documents, PDFs, zips, apps and anything else. To store a folder or several files, zip them first.

Runs offline.

## Commands

Run these inside the project folder. Replace `myfile.zip` with your file's name.

```bash
cd Static-Encoder-main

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

# PHOTO, BLACK AND WHITE (small files only)
python3 static_image.py encode --bw note.txt
python3 static_image.py encode --bw -p password note.txt
python3 static_image.py decode note.txt.png -o out-bw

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

A forgotten passphrase cannot be recovered. The default output name still contains your file's name, so use `-o` to hide it.

## Picture mode

Turns any file into a PNG of static. There are two kinds. `decode` works out which one it has.

| | Colour (default) | Black and white (`--bw`) |
|---|---|---|
| Best for | Big files | Tiny files |
| Screenshot | No | Yes, if small enough |
| JPEG or resized | No | Usually, if the squares stay clear |
| Error correction | No | Yes |
| 73 MB file | About 4,950 x 4,950 | Not possible |

### Colour

```bash
python3 static_image.py encode -p password clip.mp4
python3 static_image.py decode -p password clip.mp4.png -o out
```

Send it as a file. Do not screenshot, resize, crop, filter or convert it to JPEG. A PNG or WebP that was re-saved **without losing any pixels** still decodes.

### Black and white

```bash
python3 static_image.py encode --bw note.txt
python3 static_image.py decode screenshot.png -o out-bw
```

For screenshots:

- Capture the whole picture, including its white edge.
- Keep it straight, with nothing covering it.
- Keep it large on screen: at least 3 screen pixels per square.

### Black and white limits

| File size | Picture size (approx.) | Screenshot? |
|---|---|---|
| 500 bytes | 370 x 370 | Yes |
| 5 KB | 920 x 920 | Yes, on a large enough screen |
| 20 KB | 1,770 x 1,770 | Unlikely, too big to show at full size |
| 100 KB | 3,890 x 3,890 | No, share the file |
| Over 300 KB | Refused | Use colour or video |

- **Why so small:** each square holds 1 bit and takes 16 pixels. A colour pixel holds 3 bytes.
- **Why there is a cap:** the whole picture is built in memory. A 73 MB file would need a picture of about 104,000 x 104,000 pixels and roughly 80 GB of memory.
- The cap is `BW_MAX` in `static_image.py`. Raising it does not make big pictures practical.
- The sizes above were tested with simulated screenshots, not on a real screen.

## Setup

- Python 3.8+. No Python packages to install.
- [ffmpeg](https://ffmpeg.org/download.html) for video, and for decoding MP3 or other audio formats. On macOS: `brew install ffmpeg`
- Keep the three `.py` files in the same folder.
- To decode WebP or JPEG pictures, macOS needs nothing extra. Elsewhere, install ffmpeg.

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
