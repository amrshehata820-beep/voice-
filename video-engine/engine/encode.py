"""ffmpeg encoder: RGB frames in, H.264 MP4 with the voice track out."""
import subprocess

import numpy as np


class Encoder:
    def __init__(self, out_path, w, h, fps, audio_path, crf=19, preset="medium"):
        self.w, self.h, self.fps = w, h, fps
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{w}x{h}", "-r", str(fps), "-i", "pipe:0",
            "-i", audio_path,
            "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
            "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.1",
            "-g", str(fps * 2),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart",
            "-shortest", out_path,
        ]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                     stderr=subprocess.PIPE)

    def write(self, frame):
        try:
            if isinstance(frame, np.ndarray):
                self.proc.stdin.write(frame.astype(np.uint8).tobytes())
            else:
                self.proc.stdin.write(frame.convert("RGB").tobytes())
        except (BrokenPipeError, ValueError) as exc:
            # ffmpeg died before consuming the whole stream: surface why,
            # otherwise the caller only sees a bare Broken pipe.
            try:
                self.proc.stdin.close()
            except Exception:
                pass
            err = ""
            try:
                err = self.proc.stderr.read().decode(errors="replace")[-1500:]
            except Exception:
                pass
            raise RuntimeError(
                "ffmpeg stopped while encoding (exit %r): %s"
                % (self.proc.poll(), err.strip() or exc)) from None

    def close(self):
        self.proc.stdin.close()
        err = self.proc.stderr.read().decode()
        code = self.proc.wait()
        if code != 0:
            raise RuntimeError("ffmpeg failed: " + err[-1200:])
        return err


def normalize_audio(src, dst, lufs=-16.0):
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", src,
         "-af", f"loudnorm=I={lufs}:TP=-1.5:LRA=11",
         "-ar", "48000", "-ac", "1", dst], check=True)
    return dst


def probe_duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", path], capture_output=True, text=True)
    return float(out.stdout.strip())
