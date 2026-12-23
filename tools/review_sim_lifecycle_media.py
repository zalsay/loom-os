#!/usr/bin/env python3
"""Independently check completed media files, full-decode logs, and pins.

Does not claim visual review, modify task status, delete media or run a GUI.
"""
from pathlib import Path
import argparse,hashlib,json,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from live_capture import metadata

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''): h.update(chunk)
    return h.hexdigest()

def review(directory):
    directory=directory.resolve(strict=True)
    result=json.loads((directory/'result.json').read_text())
    assert result['media_validation']=='PASS' and len(result['outputs'])==6
    for item in result['outputs']:
        path=directory/item['path']
        assert path.is_relative_to(directory) and not path.is_symlink()
        assert path.stat().st_size==item['bytes'] and sha(path)==item['sha256']
        assert not path.with_suffix('.mov').exists()
        for suffix in ['.mp4-decode.log','.independent-decode.log']:
            actual=metadata(path.with_suffix(suffix).read_text())
            assert actual==item['media'] and not actual['audio'] and actual['fps']==30
        for n in range(3):
            assert path.with_name(path.stem+'-mp4-'+str(n)+'.jpg').stat().st_size>0
    pins=json.loads((directory/'inputs.json').read_text())
    assert all(sha(ROOT/name)==h for name,h in pins.items())
    value=dict(status='media_files_logs_sha_and_pins_verified',task_status_unchanged=result['status'],
        mp4_count=6,preserved_pins=len(pins),mp4_bytes=sum(v['bytes'] for v in result['outputs']),
        net_bytes_freed=sum(v['net_bytes_freed'] for v in result['outputs']),
        raw_mov_remaining=len(list(directory.rglob('*.mov'))),visual_review='pending',release='pending')
    with (directory/'INDEPENDENT.REVIEW.json').open('x') as f: json.dump(value,f,indent=2)
    print(json.dumps(value))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    review(parser.parse_args().directory)
