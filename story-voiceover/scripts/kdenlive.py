"""Kdenlive three-track project writer shared by the story assembly helper."""
import json
import uuid
import xml.etree.ElementTree as E
from fractions import Fraction
from pathlib import Path


def build_project(m,work):
    N=m['_frames'];fps=m['_fps'];uid='{'+str(uuid.uuid4())+'}'
    root=E.Element('mlt',{'LC_NUMERIC':'C','producer':'main_bin','root':str(work),'version':'7.0.0'})
    dar=Fraction(m['_width'],m['_height'])
    profile={'colorspace':'709','description':m['title'],'width':str(m['_width']),'height':str(m['_height']),
             'frame_rate_num':str(fps.numerator),'frame_rate_den':str(fps.denominator),'progressive':'1',
             'sample_aspect_num':'1','sample_aspect_den':'1','display_aspect_num':str(dar.numerator),'display_aspect_den':str(dar.denominator)}
    E.SubElement(root,'profile',profile);profile_path=work/'profile'
    profile_path.write_text('\n'.join(f'{k}={v}'for k,v in profile.items())+'\n')
    def prop(e,d):
        for k,v in d.items():E.SubElement(e,'property',{'name':k}).text=str(v)
    media=[]
    def producer(id,path,n,clipid,audio=False,kind='avformat'):
        p=E.SubElement(root,'producer'if kind=='color'else'chain',{'id':id,'in':'0','out':str(n-1)})
        prop(p,{'length':n,'eof':'pause','resource':str(path),'mlt_service':kind,'seekable':1})
        if kind!='color':
            prop(p,{'kdenlive:id':clipid,'kdenlive:clipname':Path(path).stem,'kdenlive:folderid':-1,'kdenlive:clip_type':1 if audio else 2,
                    'audio_index':0 if audio else -1,'video_index':-1 if audio else 0,'set.test_image'if audio else'set.test_audio':1})
            media.append((id,n))
    producer('black','black',N,0,kind='color');producer('bed',work/'music.wav',N,4,True)
    for i,c in enumerate(m['cues']):
        producer(f'v{i}',c['_clip'],c['frames'],10+i)
        if c.get('_voice_clip'):producer(f'a{i}',c['_voice_clip'],c['frames'],10000+i,True)
    def playlist(id,audio=False):
        p=E.SubElement(root,'playlist',{'id':id})
        if audio:prop(p,{'kdenlive:audio_track':1})
        return p
    def entry(pl,id,a,b):E.SubElement(pl,'entry',{'producer':id,'in':str(a),'out':str(b)})
    bg=playlist('bg',True);entry(bg,'bed',0,N-1);vo=playlist('vo',True);pic=playlist('picture')
    for i,c in enumerate(m['cues']):
        entry(pic,f'v{i}',0,c['frames']-1)
        if c.get('_voice_clip'):entry(vo,f'a{i}',0,c['frames']-1)
        else:E.SubElement(vo,'blank',{'length':str(c['frames'])})
    for name,label in [('bg','Game music'),('vo','Selected character voices'),('picture','Original game recording')]:
        audio=name!='picture';playlist(name+'B',audio)
        tr=E.SubElement(root,'tractor',{'id':name+'Track','in':'0','out':str(N-1)})
        prop(tr,{'kdenlive:track_name':label,'kdenlive:trackheight':90,'kdenlive:timeline_active':1})
        if audio:prop(tr,{'kdenlive:audio_track':1})
        for t in (name,name+'B'):E.SubElement(tr,'track',{'producer':t,'hide':'video'if audio else'audio'})
    seq=E.SubElement(root,'tractor',{'id':uid,'in':'0','out':str(N-1)})
    duration=N/float(fps);h=int(duration//3600);mi=int(duration//60%60);sec=duration%60
    prop(seq,{'kdenlive:uuid':uid,'kdenlive:clipname':m['title'],'kdenlive:sequenceproperties.hasAudio':1,'kdenlive:sequenceproperties.hasVideo':1,
         'kdenlive:sequenceproperties.activeTrack':2,'kdenlive:sequenceproperties.tracksCount':3,'kdenlive:sequenceproperties.documentuuid':uid,
         'kdenlive:control_uuid':uid,'kdenlive:duration':f'{h:02}:{mi:02}:{sec:06.3f}','kdenlive:maxduration':N,'kdenlive:producer_type':17,
         'kdenlive:id':3,'kdenlive:clip_type':0,'kdenlive:folderid':-1,'kdenlive:sequenceproperties.audioTarget':1,
         'kdenlive:sequenceproperties.videoTarget':2,'kdenlive:sequenceproperties.zonein':0,'kdenlive:sequenceproperties.zoneout':N,
         'kdenlive:sequenceproperties.zoom':5,'kdenlive:sequenceproperties.position':0,'kdenlive:sequenceproperties.guides':json.dumps([
             {'pos':c['_start']/float(fps),'comment':c['id'],'type':0}for c in m['cues']])})
    for t in ('black','bgTrack','voTrack','pictureTrack'):E.SubElement(seq,'track',{'producer':t})
    for i in (1,2):
        tr=E.SubElement(seq,'transition');prop(tr,{'a_track':0,'b_track':i,'mlt_service':'mix','kdenlive_id':'mix','internal_added':237,'always_active':1,'sum':1})
    tr=E.SubElement(seq,'transition');prop(tr,{'a_track':0,'b_track':3,'mlt_service':'qtblend','kdenlive_id':'qtblend','internal_added':237,'always_active':1})
    main=playlist('main_bin')
    prop(main,{'kdenlive:docproperties.version':'1.1','kdenlive:docproperties.documentid':int(uuid.uuid4().int%10**13),
         'kdenlive:docproperties.profile':profile_path,'kdenlive:docproperties.uuid':uid,'kdenlive:docproperties.activetimeline':uid,
         'kdenlive:docproperties.opensequences':uid,'kdenlive:docproperties.audioChannels':2,'xml_retain':1})
    entry(main,uid,0,N-1)
    for id,n in media:entry(main,id,0,n-1)
    top=E.SubElement(root,'tractor',{'id':'project','in':'0','out':str(N-1)})
    prop(top,{'kdenlive:projectTractor':1});E.SubElement(top,'track',{'producer':uid,'in':'0','out':str(N-1)})
    E.indent(root);E.ElementTree(root).write(work/'story.kdenlive',encoding='utf-8',xml_declaration=True)
