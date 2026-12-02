# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow"]
# ///
"""Tiny offline render verifies targeted reuse and un-ducked source bed."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import numpy as np
import sys
sys.dont_write_bytecode = True
import story


class StoryCacheTest(unittest.TestCase):
    def test_targeted_replacement_preserves_unaffected_media_and_bed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def ff(*args):
                subprocess.run(['ffmpeg', '-v', 'error', '-y', *map(str,args)], check=True)
            ff('-f','lavfi','-i','testsrc2=size=160x90:rate=10:duration=2','-c:v','libx264',root/'source.mp4')
            for name,frequency,duration in [('a',440,.5),('b',660,.5),('replacement',880,.5),('bed',220,2)]:
                ff('-f','lavfi','-i',f'sine=frequency={frequency}:duration={duration}', '-af','volume=0.1',root/f'{name}.wav')
            manifest={'version':1,'title':'Tone fixture','story_id':'fixture','voiced_characters':['Fixture'],
                'fps':10,'source':{'path':'source.mp4','fps':10},'music':{'path':'bed.wav'},
                'output_dir':'build','coverage':{'expected_ids':['one','two'],'excluded':{}},
                'cues':[{'id':name,'script_ids':[name],'speaker':'Fixture','text':name,
                    'source_in':i*10,'source_out':(i+1)*10,'frames':10,
                    'voice':{'path':audio+'.wav'}} for i,(name,audio) in enumerate([('one','a'),('two','b')])]}
            path=root/'story.json';path.write_text(json.dumps(manifest))
            m=story.load(path);work=root/'build';story.build(m,work);story.verify(m,work,True)
            old_video=[(c['_clip'],c['_clip'].stat().st_mtime_ns) for c in m['cues']]
            untouched=m['cues'][1]['_voice_clip'];stamp=untouched.stat().st_mtime_ns
            before=story.sha(work/'music.wav')
            self.assertTrue(np.array_equal(story.pcm(root/'bed.wav'),story.pcm(work/'music.wav')))
            manifest['cues'][0]['voice']['path']='replacement.wav';path.write_text(json.dumps(manifest))
            changed=story.load(path);story.build(changed,work);story.verify(changed,work,True)
            self.assertEqual(changed['cues'][1]['_voice_clip'],untouched)
            self.assertEqual(untouched.stat().st_mtime_ns,stamp)
            self.assertNotEqual(changed['cues'][0]['_voice_clip'],m['cues'][0]['_voice_clip'])
            self.assertEqual(story.sha(work/'music.wav'),before)
            for file,mtime in old_video:
                self.assertEqual(file.stat().st_mtime_ns,mtime)


if __name__=='__main__':unittest.main()
