# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow"]
# ///
"""Assemble recorded story footage and selected audio. No TTS calls or uploads."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import subprocess
import tempfile
import wave
import xml.etree.ElementTree as E
from fractions import Fraction
from pathlib import Path
import numpy as np
from kdenlive import build_project

RATE = 48000
ENCODER_VERSION = 1


def run(args):
    p = subprocess.run(list(map(str,args)),capture_output=True)
    if p.returncode: raise RuntimeError(p.stderr.decode(errors='replace')[-5000:])
    return p.stdout


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n');tmp.replace(path)


def probe(path,count=False):
    return json.loads(run(['ffprobe','-v','error',*(['-count_frames'] if count else []),
                          '-show_streams','-show_format','-of','json',path]))


def duration(info): return float(info['format']['duration'])


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()


def canonical(m):
    def strip(x):
        if isinstance(x,dict):return {k:strip(v) for k,v in x.items() if not k.startswith('_')}
        if isinstance(x,list):return [strip(v) for v in x]
        return x
    return hashlib.sha256(json.dumps(strip(m),sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def audio_fingerprints(m):
    paths={c['voice']['_path'] for c in m['cues'] if c.get('voice')}
    if m.get('music'):paths.add(m['music']['_path'])
    return {str(p):sha(p) for p in sorted(paths)}


def load(path,limit=None):
    path=path.resolve();m=json.loads(path.read_text());base=path.parent
    def resolve(p): return (base/Path(p)).resolve()
    m['_source']=resolve(m['source']['path']);m['_output']=resolve(m.get('output_dir','build'))
    m['_fps']=Fraction(str(m['fps']));m['_sfps']=Fraction(str(m['source']['fps']))
    if m.get('music'):m['music']['_path']=resolve(m['music']['path'])
    for c in m['cues']:
        if c.get('voice'):c['voice']['_path']=resolve(c['voice']['path'])
    if limit:m['cues']=m['cues'][:limit];m['_partial']=True
    validate(m);return m


def validate(m):
    if m.get('version')!=1:raise ValueError('Manifest version must be 1')
    fps,sfps=float(m['_fps']),float(m['_sfps'])
    if min(fps,sfps)<=0:raise ValueError('FPS must be positive')
    info=probe(m['_source']);v=next(s for s in info['streams'] if s['codec_type']=='video')
    if abs(float(Fraction(v['avg_frame_rate']))-sfps)>.01:
        raise ValueError('Declared source FPS differs from actual; handle VFR explicitly')
    if v.get('sample_aspect_ratio','1:1') not in ('1:1','N/A'):
        raise ValueError('Normalize non-square source pixels explicitly first')
    w,h=v['width'],v['height'];crop=m['source'].get('crop')
    if crop:
        if not m['source'].get('crop_authorized') or not m['source'].get('dialogue_preserved'):
            raise ValueError('Crop requires crop_authorized and dialogue_preserved evidence')
        x,y,cw,ch=(crop[k] for k in ('x','y','width','height'))
        if any(type(a)is not int or a%2 for a in (x,y,cw,ch)) or min(x,y)<0 or min(cw,ch)<=0 or x+cw>w or y+ch>h:
            raise ValueError('Crop must be even, positive, and inside source')
        w,h=cw,ch
    if w%2 or h%2:raise ValueError('yuv420p requires even dimensions')
    m['_width'],m['_height']=w,h
    cues=m['cues'];offset=0;covered=[];warnings=[];audio_info={}
    if not cues or len({c['id'] for c in cues})!=len(cues):raise ValueError('Cues need unique IDs')
    for i,c in enumerate(cues):
        a,b,n=c['source_in'],c['source_out'],c['frames']
        if any(type(x)is not int for x in (a,b,n)) or a<0 or b<=a or n<=0:
            raise ValueError(f"{c['id']}: invalid frame interval")
        if b/sfps>duration(info)+1/sfps:raise ValueError(f"{c['id']}: source ends beyond EOF")
        if i and cues[i-1]['source_out']!=a and not c.get('discontinuity_reason'):
            raise ValueError(f"{c['id']}: source gap/overlap needs discontinuity_reason")
        speed=(b-a)/sfps/(n/fps)
        if speed<.5 or speed>2:warnings.append(f"{c['id']}: {speed:.2f}x picture speed; review motion/readability")
        if c.get('voice'):
            if c.get('speaker')not in m['voiced_characters']:raise ValueError(f"{c['id']}: unrequested speaker")
            a=c['voice'];path=a['_path']
            if path not in audio_info:audio_info[path]=probe(path)
            ai=audio_info[path]
            if not any(s['codec_type']=='audio' for s in ai['streams']):raise ValueError('Voice has no audio')
            start=float(a.get('in',0));end=float(a.get('out',duration(ai)));delay=float(a.get('offset',0))
            if start<0 or end<=start or delay<0 or end>duration(ai)+.05:raise ValueError(f"{c['id']}: invalid audio trim")
            if end-start+delay>n/fps+.5/RATE:
                raise ValueError(f"{c['id']}: speech exceeds slot; extend picture or regenerate, never truncate")
            a['_end']=end
        covered.extend(map(str,c.get('script_ids',[])));c['_start']=offset;offset+=n
    if len(covered)!=len(set(covered)):raise ValueError('Repeated script IDs: account for branch duplication explicitly')
    if not m.get('_partial'):
        cov=m.get('coverage',{});expected=set(map(str,cov.get('expected_ids',[])))
        excluded={str(k):v for k,v in cov.get('excluded',{}).items()}
        if not expected or any(not str(v).strip() for v in excluded.values()):raise ValueError('Expected IDs and exclusion reasons required')
        if set(covered)&set(excluded) or set(covered)|set(excluded)!=expected:raise ValueError('Script coverage differs from expected IDs')
    if m.get('music'):
        b=m['music']
        if duration(probe(b['_path']))+.05<offset/fps and not b.get('loop'):
            raise ValueError('Music too short; supply full bed or explicitly set loop=true')
    m['_frames']=offset;m['_warnings']=warnings


def pcm(path,filters=None,length=None,loop=False):
    args=['ffmpeg','-v','error',*(['-stream_loop','-1'] if loop else []),'-i',path,'-map','0:a:0','-vn']
    if filters:args+=['-af',filters]
    if length is not None:args+=['-t',length]
    return np.frombuffer(run(args+['-ar',RATE,'-ac','2','-f','s16le','-']),dtype='<i2').reshape(-1,2).copy()


def wav(path,samples):
    with wave.open(str(path),'wb')as f:
        f.setparams((2,2,RATE,0,'NONE','not compressed'));f.writeframes(samples.astype('<i2').tobytes())


def prepare(m,work):
    work.mkdir(parents=True,exist_ok=True);clips=work/'clips';clips.mkdir(exist_ok=True)
    source_hash=sha(m['_source']);fps=float(m['_fps']);sfps=float(m['_sfps'])
    audio_cache=work/'audio-clips';audio_cache.mkdir(exist_ok=True)
    audio_hashes={}
    N=round(m['_frames']*RATE/fps);voice=np.zeros((N,2),dtype=np.int32)
    for i,c in enumerate(m['cues']):
        a,b,n=c['source_in'],c['source_out'],c['frames'];d=(b-a)/sfps;target=n/fps
        lead=min(.6,d*.3);tail=min(.2,d*.1)
        if target>d:
            scale=(target-lead-tail)/(d-lead-tail)
            expr=f'if(lt(T,{lead}),T,if(lt(T,{d-tail}),{lead}+(T-{lead})*{scale},{target-tail}+T-{d-tail}))'
        else:expr=f'T*{target/d}'
        settings={'sha':source_hash,'a':a,'b':b,'frames':n,'fps':str(m['_fps']),
                  'crop':m['source'].get('crop'),'crf':17,'encoder_version':ENCODER_VERSION}
        digest=hashlib.sha256(json.dumps(settings,sort_keys=True).encode()).hexdigest()[:20]
        out=clips/f'{i:03}-{digest}.mp4'
        if not out.exists():
            vf=[f'trim=end_frame={b-a}','setpts=PTS-STARTPTS','settb=AVTB',f"setpts='{expr}/TB'"]
            if m['source'].get('crop'):vf+=['crop={width}:{height}:{x}:{y}'.format(**m['source']['crop'])]
            vf+=['setsar=1',f"fps={m['_fps']}"]
            tmp=out.with_suffix('.part.mp4')
            run(['ffmpeg','-v','error','-y','-ss',a/sfps,'-t',d,'-i',m['_source'],'-vf',','.join(vf),
                 '-an','-frames:v',n,'-c:v','libx264','-threads','4','-preset','fast','-crf','17','-pix_fmt','yuv420p',tmp])
            count=int(next(s for s in probe(tmp,True)['streams']if s['codec_type']=='video')['nb_read_frames'])
            if count!=n:tmp.unlink(missing_ok=True);raise RuntimeError(f"{c['id']}: {count} frames, expected {n}")
            tmp.replace(out)
        c['_clip']=out
        start=round(c['_start']*RATE/fps);stop=round((c['_start']+n)*RATE/fps)
        if c.get('voice'):
            v=c['voice']
            if v['_path'] not in audio_hashes:audio_hashes[v['_path']]=sha(v['_path'])
            settings={'source':audio_hashes[v['_path']], 'in':v.get('in',0), 'out':v['_end'],
                      'gain_db':v.get('gain_db',0), 'offset':v.get('offset',0), 'samples':stop-start, 'recipe':1}
            key=hashlib.sha256(json.dumps(settings,sort_keys=True).encode()).hexdigest()[:24]
            path=audio_cache/f'{key}.wav'
            if path.exists():
                slot=pcm(path).astype(np.int32)
                if len(slot)!=stop-start:raise ValueError('Cached voice slot duration differs; remove damaged cache entry')
            else:
                raw=pcm(v['_path'],f"atrim=start={v.get('in',0)}:end={v['_end']},asetpts=PTS-STARTPTS")
                samples=np.rint(raw.astype(np.float64)*10**(v.get('gain_db',0)/20)).astype(np.int32)
                if np.abs(samples).max(initial=0)>32767:raise ValueError('Voice gain clips')
                delay=round(v.get('offset',0)*RATE)
                if len(samples)+delay>stop-start:raise ValueError(f"{c['id']}: decoded voice exceeds slot; never truncate")
                slot=np.zeros((stop-start,2),dtype=np.int32);slot[delay:delay+len(samples)]=samples
                tmp=path.with_suffix('.part.wav');wav(tmp,slot);tmp.replace(path)
            c['_voice_clip']=path;voice[start:stop]=slot
        print(f"{i+1}/{len(m['cues'])} {c['id']}",flush=True)
    bed=np.zeros((N,2),dtype=np.int32)
    if m.get('music'):
        b=m['music'];raw=pcm(b['_path'],length=N/RATE,loop=b.get('loop',False))
        if len(raw)<N-1:raise ValueError('Music decoded shorter than timeline')
        raw=np.rint(raw.astype(np.float64)*10**(b.get('gain_db',0)/20)).astype(np.int32)
        bed[:min(N,len(raw))]=raw[:N]
    mix=voice+bed;peak=int(np.abs(mix).max(initial=0))
    if max(peak,int(np.abs(bed).max(initial=0)))>32767:raise ValueError('Mix clips; lower gains')
    wav(work/'voice.wav',voice);wav(work/'music.wav',bed);wav(work/'mix.wav',mix)
    (work/'concat.txt').write_text(''.join(f"file 'clips/{c['_clip'].name}'\n"for c in m['cues']))
    return source_hash,peak


def subtitles(m,work):
    def tc(n):
        ms=round(n/float(m['_fps'])*1000);h,ms=divmod(ms,3600000);mi,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
        return f'{h:02}:{mi:02}:{s:02},{ms:03}'
    for key,lang in [('text',m.get('voice_language','und')),('screen_text',m.get('screen_language','und'))]:
        cues=[c for c in m['cues']if c.get(key)]
        if not cues:continue
        (work/f'{key}.{lang}.srt').write_text('\n\n'.join(
            f"{i+1}\n{tc(c['_start'])} --> {tc(c['_start']+c['frames'])}\n{c[key]}"for i,c in enumerate(cues))+'\n')


def build(m,work):
    inputs={m['_source'],*[c['voice']['_path']for c in m['cues']if c.get('voice')]}
    if m.get('music'):inputs.add(m['music']['_path'])
    if any(p.is_relative_to(work)for p in inputs):
        raise ValueError('Keep input recordings/audio outside the build directory')
    if (work/'story.mp4').exists()and not (work/'build.json').exists():
        raise ValueError('Output contains an unowned story.mp4; choose a separate build directory')
    source_hash,peak=prepare(m,work);build_project(m,work);subtitles(m,work)
    tmp=work/'story.part.mp4'
    run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',work/'concat.txt','-i',work/'mix.wav',
         '-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','192k','-movflags','+faststart',tmp])
    tmp.replace(work/'story.mp4')
    save(work/'build.json',{'manifest_sha256':canonical(m),'source_sha256':source_hash,'audio_sha256':audio_fingerprints(m),'partial':bool(m.get('_partial')),
         'frames':m['_frames'],'fps':str(m['_fps']),'mix_peak_s16':peak,'warnings':m['_warnings'],
         'editor_open_test':'not performed by helper','full_audiovisual_review':'not performed by helper','speech_generated':False})
    print(work/'story.mp4')


def verify(m,work,decode):
    info=probe(work/'story.mp4',True);v=next(s for s in info['streams']if s['codec_type']=='video')
    if (v['width'],v['height'],int(v['nb_read_frames']),Fraction(v['r_frame_rate']))!=(m['_width'],m['_height'],m['_frames'],m['_fps']):
        raise ValueError('Export dimensions, frame count or FPS differ from manifest')
    if not any(s['codec_type']=='audio' for s in info['streams']):raise ValueError('Export missing audio')
    xml=E.parse(work/'story.kdenlive');ids=[x.get('id')for x in xml.iter()if x.get('id')]
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate MLT IDs')
    resources=[p.text for p in xml.findall('.//property[@name="resource"]')if p.text!='black']
    missing=[p for p in resources if not Path(p).exists()]
    if missing:raise ValueError(f'Missing Kdenlive resources: {missing}')
    saved=json.loads((work/'build.json').read_text())
    if saved['manifest_sha256']!=canonical(m):raise ValueError('Manifest changed since build')
    if saved['source_sha256']!=sha(m['_source']):raise ValueError('Source changed since build')
    if saved['audio_sha256']!=audio_fingerprints(m):raise ValueError('Selected audio changed since build')
    voice=pcm(work/'voice.wav').astype(np.int32);bed=pcm(work/'music.wav').astype(np.int32)
    # Check the per-cue files actually referenced by Kdenlive, not only stems.
    producers={e.get('id'):e.findtext('property[@name="resource"]')for e in xml.getroot()if e.tag in ('chain','producer')}
    reconstructed=np.zeros_like(voice);cursor=0;fps=float(m['_fps'])
    for item in xml.find('.//playlist[@id="vo"]'):
        if item.tag=='property':continue
        if item.tag=='blank':cursor+=int(item.get('length'));continue
        if item.tag!='entry':continue
        if int(item.get('in'))!=0:raise ValueError('Unexpected voice clip trim in generated project')
        frames=int(item.get('out'))+1
        samples=pcm(producers[item.get('producer')]).astype(np.int32)
        start=round(cursor*RATE/fps);stop=round((cursor+frames)*RATE/fps)
        if len(samples)!=stop-start:raise ValueError('Per-cue audio length differs from timeline')
        reconstructed[start:stop]=samples;cursor+=frames
    if not np.array_equal(reconstructed,voice):raise ValueError('Per-cue Kdenlive voice differs from stem')
    if not np.array_equal(voice+bed,pcm(work/'mix.wav').astype(np.int32)):raise ValueError('Kdenlive audio differs from mix')
    if decode:run(['ffmpeg','-v','error','-i',work/'story.mp4','-f','null','-'])
    report={'technical_pass':True,'full_decode_pass':True if decode else None,'width':v['width'],'height':v['height'],
            'fps':v['r_frame_rate'],'frames':int(v['nb_read_frames']),'duration':duration(info),'cue_count':len(m['cues']),
            'partial':bool(m.get('_partial')),'missing_project_resources':missing,'kdenlive_audio_matches_preencode_mix':True,
            'warnings':m['_warnings'],'full_audiovisual_review':'not performed by helper','editor_open_test':'not performed by helper'}
    save(work/'verification.json',report);print(json.dumps(report,indent=2))


def contacts(m,work,out):
    from PIL import Image,ImageDraw
    out.mkdir(parents=True,exist_ok=True);cells=[]
    with tempfile.TemporaryDirectory(prefix='story-contact-')as tmp:
        frames=sorted({n for c in m['cues']for n in (c['_start'],c['_start']+c['frames']-1)})
        # Decode once, selecting by frame index rather than rounded timestamps.
        expr='+'.join(f'eq(n\\,{n})'for n in frames)
        run(['ffmpeg','-v','error','-y','-i',work/'story.mp4','-vf',f'select={expr},scale=480:-1',
             '-fps_mode','vfr','-start_number','0',str(Path(tmp)/'frame-%04d.png')])
        selected={frame:Path(tmp)/f'frame-{i:04}.png'for i,frame in enumerate(frames)}
        for i,c in enumerate(m['cues']):
            for label,frame in [('first',c['_start']),('last',c['_start']+c['frames']-1)]:
                target=selected[frame]
                with Image.open(target)as im:pic=im.convert('RGB').copy()
                cell=Image.new('RGB',(480,pic.height+26),'black');cell.paste(pic,(0,26))
                ImageDraw.Draw(cell).text((5,5),f"{i:02} {c['id']} {label}",fill='yellow');cells.append(cell)
    for page in range(math.ceil(len(cells)/20)):
        batch=cells[page*20:(page+1)*20];h=max(x.height for x in batch);sheet=Image.new('RGB',(1920,h*math.ceil(len(batch)/4)),'black')
        for i,im in enumerate(batch):sheet.paste(im,(i%4*480,i//4*h))
        sheet.save(out/f'boundaries-{page+1:02}.jpg',quality=90)
    print(out)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['init','validate','build','verify','contacts']);p.add_argument('manifest',type=Path)
    p.add_argument('--limit',type=int);p.add_argument('--work-dir',type=Path);p.add_argument('--output-dir',type=Path)
    p.add_argument('--decode',action='store_true');a=p.parse_args()
    if a.command=='init':
        if a.manifest.exists():raise ValueError('Manifest already exists')
        a.manifest.parent.mkdir(parents=True,exist_ok=True)
        a.manifest.write_text((Path(__file__).resolve().parents[1]/'assets/story.example.json').read_text());return
    if a.limit is not None and (a.limit<=0 or not a.work_dir):raise ValueError('--limit needs a positive count and separate --work-dir')
    m=load(a.manifest,a.limit);work=a.work_dir.resolve()if a.work_dir else m['_output']
    if a.limit and work==m['_output']:raise ValueError('Rehearsal --work-dir must differ from production output_dir')
    if a.command=='validate':print(json.dumps({'cues':len(m['cues']),'frames':m['_frames'],'warnings':m['_warnings']},indent=2))
    elif a.command=='build':build(m,work)
    elif a.command=='verify':verify(m,work,a.decode)
    elif a.command=='contacts':contacts(m,work,a.output_dir or work/'review')


if __name__=='__main__':main()
