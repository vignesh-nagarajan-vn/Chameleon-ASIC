"""Cut the video of demos/video/SCRIPT.md from its shots and the voice.

    python scripts/video/assemble.py [--voice FOLDER] [--out FILE]

Shots come from demos/video/out (render.sh), their order and lengths from
demos/video/shots.json. The voice is one file per section, 1.wav to 8.wav (or
.mp3, .m4a, .flac). A section lasts as long as its voice, and its shots are
stretched or cut in proportion. A section without a voice file is silent, with
the planned lengths. Captions come from the quoted lines of the script and go
next to the video as an .srt file.

Needs ffmpeg, or `pip install imageio-ffmpeg`.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
VIDEO = os.path.join(ROOT, 'demos', 'video')
FPS, WIDTH, HEIGHT = 30, 1920, 1080
BREATH = 0.7                    # seconds of quiet after each section


def ffmpeg():
    found = shutil.which('ffmpeg')
    if not found:
        import imageio_ffmpeg
        found = imageio_ffmpeg.get_ffmpeg_exe()
    return found


def run(*args):
    done = subprocess.run([ffmpeg(), '-y', '-hide_banner', *map(str, args)],
                          capture_output=True, text=True, errors='replace')
    if done.returncode:
        sys.exit(done.stderr[-2000:])
    return done.stderr


def length(path):
    """Seconds of a clip or a voice file, measured by decoding it."""
    times = re.findall(r'time=(\d+):(\d+):([\d.]+)', run('-i', path, '-f', 'null', '-'))
    h, m, s = times[-1]
    return int(h) * 3600 + int(m) * 60 + float(s)


def spoken():
    """The text of each section, without the marks for the speaker."""
    text = open(os.path.join(VIDEO, 'SCRIPT.md'), encoding='utf-8').read()
    out = []
    for section in re.split(r'^## (?=\d+\. )', text, flags=re.M)[1:]:
        lines = [line[2:] for line in section.split('\n## ')[0].splitlines() if line.startswith('> ')]
        out.append(re.sub(r'\s*\*\*\(n\)\*\*', '', ' '.join(lines)))
    return out


def captions(sections, path):
    """Sentences, each on screen for its share of the words."""
    def stamp(t):
        ms = round(t * 1000)
        return '%02d:%02d:%02d,%03d' % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)
    n, at, out = 0, 0.0, []
    for text, voice, total in sections:
        parts = re.findall(r'[^.?!:]+[.?!:]+(?=\s|$)', text) or [text]
        words = sum(len(p.split()) for p in parts)
        t = at
        for part in parts:
            n += 1
            end = t + voice * len(part.split()) / words
            out.append(f'{n}\n{stamp(t)} --> {stamp(end)}\n{part.strip()}\n')
            t = end
        at += total
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(out))


def cut(shot, seconds, path):
    """One shot of exactly this many seconds."""
    src = os.path.join(VIDEO, 'out', shot['file'])
    fit = (f'scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease:flags=lanczos,'
           f'pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:white,setsar=1')
    if src.endswith('.png'):
        if 'zoom' in shot:
            x, y = shot['zoom']
            frames = round(seconds * FPS)
            fit = (f'scale=3840:2160:force_original_aspect_ratio=decrease,pad=3840:2160:(ow-iw)/2:(oh-ih)/2:white,'
                   f"zoompan=z='1+1.2*on/{frames}':x='(iw-iw/zoom)*{x}':y='(ih-ih/zoom)*{y}'"
                   f':d=1:s={WIDTH}x{HEIGHT}:fps={FPS},setsar=1')
        source = ['-loop', 1, '-framerate', FPS, '-i', src]
    else:
        # A clip that is too short stands on its last picture.
        start = max(length(src) - seconds, 0) if shot.get('end') else shot.get('from', 0)
        source = ['-ss', f'{start:.3f}', '-i', src]
        fit += f',tpad=stop_mode=clone:stop_duration={seconds:.3f}'
    # Pictures and clips arrive with different color matrices. The parts are
    # joined without encoding again, so all must leave here with the same one.
    color = ('scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,'
             'setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv')
    run(*source, '-t', f'{seconds:.3f}', '-vf', f'{fit},fps={FPS},{color}', '-an',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', 18, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--voice', default=os.path.join(VIDEO, 'voice'))
    parser.add_argument('--out', default=os.path.join(VIDEO, 'out', 'chameleon.mp4'))
    args = parser.parse_args()
    shots = json.load(open(os.path.join(VIDEO, 'shots.json'), encoding='utf-8'))['sections']
    texts = spoken()
    assert len(shots) == len(texts), f'{len(shots)} sections of shots, {len(texts)} in the script'
    missing = [s['file'] for section in shots for s in section
               if not os.path.exists(os.path.join(VIDEO, 'out', s['file']))]
    if missing:
        sys.exit('render first: ' + ', '.join(dict.fromkeys(missing)))

    with tempfile.TemporaryDirectory() as tmp:
        jobs, sections, sound = [], [], []
        for n, (section, text) in enumerate(zip(shots, texts), 1):
            planned = sum(s['seconds'] for s in section)
            voice = next((p for e in ('wav', 'mp3', 'm4a', 'flac')
                          for p in [os.path.join(args.voice, f'{n}.{e}')] if os.path.exists(p)), None)
            spoken_for = length(voice) if voice else planned
            # Whole frames, so that picture and sound cannot drift apart.
            total = round((spoken_for + (BREATH if voice else 0)) * FPS) / FPS
            done = 0
            for k, shot in enumerate(section):
                upto = round(total * FPS * sum(s['seconds'] for s in section[:k + 1]) / planned)
                jobs.append((shot, (upto - done) / FPS, os.path.join(tmp, f'{n}-{k}.mp4')))
                done = upto
            wav = os.path.join(tmp, f'{n}.wav')
            source = ['-i', voice] if voice else ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=mono']
            level = 'loudnorm=I=-16:TP=-1.5,' if voice else ''
            run(*source, '-af', f'{level}aresample=48000,apad', '-t', f'{total:.4f}', '-ac', 1, wav)
            sound.append(wav)
            sections.append((text, spoken_for, total))
            print(f'section {n}: {total:5.1f} s, ' + (f'voice {spoken_for:.1f} s' if voice else
                  f'no voice, {len(text.split()) / planned * 60:.0f} words a minute as planned'))
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda job: cut(*job), jobs))
        for name, files in (('v', [j[2] for j in jobs]), ('a', sound)):
            with open(os.path.join(tmp, name + '.txt'), 'w') as f:
                f.writelines(f"file '{os.path.basename(p)}'\n" for p in files)
        srt = os.path.splitext(args.out)[0] + '.srt'
        captions(sections, srt)
        run('-f', 'concat', '-i', os.path.join(tmp, 'v.txt'), '-f', 'concat', '-i', os.path.join(tmp, 'a.txt'),
            '-i', srt, '-map', '0:v', '-map', '1:a', '-map', '2:s', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '160k',
            '-c:s', 'mov_text', '-metadata:s:s:0', 'language=eng', '-movflags', '+faststart', args.out)
    print(f'{args.out}: {length(args.out):.1f} s; captions in {os.path.basename(srt)}')


if __name__ == '__main__':
    main()
