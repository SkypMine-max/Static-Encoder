# Static Drive

Turns any file into a video of black and white static, and back again. Runs offline. (works with any type of files)

## Setup
Needs Python 3.8+ and [ffmpeg](https://ffmpeg.org/download.html).
No Python packages to install.

On macOS: `brew install ffmpeg`

## Use

    python3 static_drive.py encode photo.jpg            # makes photo.jpg.mp4
    python3 static_drive.py decode photo.jpg.mp4 -o out # recovers into out/ (create it first)

## Notes
- Videos are many times larger than the original file.
- Using a video site as file storage may break its terms and get your account banned. Keep another copy of your files.
- There is no encryption: anyone with the video can recover the file.
- Made with Claud

# EXAMPLE 

**used image:**

<img width="395" height="506" alt="images" src="https://github.com/user-attachments/assets/9287762d-626d-4108-a224-70af8b5568d0" />

**output video:**

https://github.com/user-attachments/assets/c373d237-c455-471c-b346-9d1a5d1c438c

## Signature 

- RSA key **20D11F7BF1281F4A14FC5AE72A0A42667FDF5FAC**
- The **signature.asc** can be found as a release to verify the signature


