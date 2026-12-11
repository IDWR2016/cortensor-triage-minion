#!/usr/bin/env python3
"""Assemble demo video: one slide per narration segment, durations from
the actual mp3 lengths (+0.4s tail pad per segment). Hard cuts, no xfade.
Output: triage-minion-demo.mp4 (1280x720, 30fps, H.264 + AAC).
"""
import json, subprocess, sys, os

D = "/home/hatch/workspace/dorahacks/cortensor-hackathon-5/demo-video"
SLIDES = ["01-title", "02-problem", "03-how-it-works", "04-real-run",
          "05-tool-calls", "06-results", "07-reproduce", "08-closing"]

def probe(path):
    out = subprocess.check_output([
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", path], text=True)
    return float(json.loads(out)["format"]["duration"])

def run(cmd):
    print("+", " ".join(cmd))
    subprocess.check_call(cmd)

segs = []
for i, slide in enumerate(SLIDES, 1):
    dur = probe(f"{D}/audio/seg{i}.mp3")
    segs.append((slide, dur))
    print(f"seg{i} {slide}: audio {dur:.2f}s")

total = sum(d + 0.4 for _, d in segs)
print(f"total video ~{total:.1f}s")

# Build one clip per segment: still image + its mp3, padded with silence tail
clips = []
for i, (slide, dur) in enumerate(segs, 1):
    vdur = dur + 0.4
    clip = f"{D}/audio/clip{i}.mp4"
    run(["ffmpeg", "-y", "-v", "error",
         "-loop", "1", "-t", f"{vdur:.3f}", "-i", f"{D}/slides/{slide}.png",
         "-i", f"{D}/audio/seg{i}.mp3",
         "-filter_complex",
         f"[1:a]apad=whole_dur={vdur:.3f}[a]",
         "-map", "0:v", "-map", "[a]",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
         "-c:a", "aac", "-b:a", "128k",
         "-shortest", clip])
    clips.append(clip)

# Concat
with open(f"{D}/audio/concat.txt", "w") as f:
    for c in clips:
        f.write(f"file '{c}'\n")
out = f"{D}/triage-minion-demo.mp4"
run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
     "-i", f"{D}/audio/concat.txt", "-c", "copy", out])
print("wrote", out, "duration", probe(out))
