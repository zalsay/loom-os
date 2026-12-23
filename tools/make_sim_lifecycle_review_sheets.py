#!/usr/bin/env python3
"""Make labelled contact sheets from actual final MP4 review frames.

This is an offline review aid, not synthetic UI evidence or a substitute for
full media decoding/publication review. Inputs are the three existing frames
per final MP4, output is new and never overwrites a frame or video.
"""
from pathlib import Path
import argparse,subprocess
FF=Path('/private/tmp/loom-camera.bv0azJ/imageio_ffmpeg/binaries/ffmpeg-macos-aarch64-v7.1')

def make(directory):
    output=directory/'review-sheets'; output.mkdir()
    for phase in ('preflight','formal'):
        for role in ('Safari','Otty','MAC-camera-preview'):
            stem=directory/phase/role
            for n in range(3): assert stem.with_name(role+'-mp4-'+str(n)+'.jpg').is_file()
            subprocess.run([str(FF),'-hide_banner','-nostdin','-loglevel','error',
                '-framerate','1','-start_number','0','-i',str(stem)+'-mp4-%d.jpg',
                '-vf','scale=800:-1,tile=3x1','-frames:v','1','-update','1','-n',
                str(output/(phase+'-'+role+'.jpg'))],check=True,timeout=20)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    make(parser.parse_args().directory)
