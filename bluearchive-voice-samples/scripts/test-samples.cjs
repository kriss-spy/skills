#!/usr/bin/env node
'use strict';
// Offline integration checks with generated tones; these are not voice samples.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');
const {execFile} = require('node:child_process');
const {promisify} = require('node:util');
const exec = promisify(execFile);
const helper = path.join(__dirname, 'samples.cjs');
const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'voice-reference-test-'));
async function cli(...args) { return exec(process.execPath, [helper, ...args], {cwd: scratch}); }
async function mustFail(args) {
  await assert.rejects(cli(...args));
}
(async () => {
  let server;
  try {
    for (const [name, rate, channels] of [['First', 22050, 1], ['Second', 48000, 2]]) {
      await exec('ffmpeg', ['-v', 'error', '-f', 'lavfi', '-i', `sine=frequency=440:duration=0.6:sample_rate=${rate}`,
        '-ac', String(channels), '-c:a', 'libmp3lame', path.join(scratch, name + '.mp3')]);
    }
    server = http.createServer((req, res) => {
      const key = req.url.split('?')[0];
      if (key === '/bad.mp3') { res.end('<html>not audio</html>'); return; }
      const name = key.split('/').pop().replace('.ogg.mp3', '.mp3');
      if (!['First.mp3', 'Second.mp3'].includes(name)) { res.writeHead(404); res.end(); return; }
      fs.createReadStream(path.join(scratch, name)).pipe(res);
    });
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    const base = `http://127.0.0.1:${server.address().port}`;
    fs.writeFileSync(path.join(scratch, 'page.html'), `<table>
      <tr><td>Question &amp; answer</td><td><audio><source src='/First.ogg.mp3?version=1&amp;x=2' type='audio/mpeg'></audio></td></tr>
      <tr><td>Duplicate player</td><td><source src='/First.ogg.mp3'></td></tr>
      <tr><td>Another line</td><td><source src='${base}/Second.ogg.mp3'></td></tr></table>`);
    await cli('inspect', '--url', base + '/audio', '--html', 'page.html', '--out', 'catalog.json');
    const catalog = JSON.parse(fs.readFileSync(path.join(scratch, 'catalog.json')));
    assert.equal(catalog.clips.length, 2);
    assert.equal(catalog.clips[0].text, 'Question & answer');
    assert(catalog.clips[0].source.endsWith('?version=1&x=2'));
    const plan = {name: 'fixture', language: 'test tones', clips: catalog.clips.map((c, i) => ({id: c.id, label: `clip_${i}`, reason: 'Fixture'})), starter_ids: ['First', 'Second']};
    fs.writeFileSync(path.join(scratch, 'plan.json'), JSON.stringify(plan));
    const args = ['build', '--catalog', 'catalog.json', '--selection', 'plan.json', '--out', 'package'];
    await cli(...args);
    const manifest = JSON.parse(fs.readFileSync(path.join(scratch, 'package/sources.json')));
    assert.equal(manifest.clips.length, 2);
    assert.equal(manifest.starter.channels, 1);
    assert.equal(manifest.starter.sample_rate, '44100');
    assert(Math.abs(manifest.starter.duration_seconds - 1.2) < 0.15);
    for (const clip of manifest.clips) {
      assert.deepEqual(fs.readFileSync(path.join(scratch, 'package', clip.file)), fs.readFileSync(path.join(scratch, clip.id + '.mp3')));
    }
    const archive = path.join(scratch, 'package/fixture-voice-samples.zip');
    await exec('unzip', ['-t', archive]);
    const entries = (await exec('unzip', ['-Z1', archive])).stdout.split('\n');
    assert(entries.includes(manifest.clips[0].file));
    assert(entries.includes(manifest.starter.file));
    await mustFail(args); // Preserve an existing deliverable.
    // Whole-line target selection may overshoot, with separately accounted joins/padding.
    plan.assembly = {format:'wav', target_seconds:0.7, gap_seconds:0.1};
    fs.writeFileSync(path.join(scratch,'plan.json'),JSON.stringify(plan));
    await cli(...args.slice(0,-1),'whole-lines');
    const whole = JSON.parse(fs.readFileSync(path.join(scratch,'whole-lines/sources.json')));
    assert.equal(whole.starter.clip_ids.length,2);
    assert(whole.starter.content_seconds > 1.19);
    assert(Math.abs(whole.starter.join_seconds-0.1)<1e-6);
    assert.equal(whole.starter.padding_seconds,0);
    assert(whole.starter.duration_seconds>1.29);
    assert.equal(whole.starter.segments[1].clip_id,'Second');
    assert(Math.abs(whole.starter.segments[1].output_in_seconds-0.7)<0.001);
    // Local PV/CM fallback retains full context, exact intervals, all unprocessed
    // character material and a distinct supplied separation candidate.
    await exec('ffmpeg',['-v','error','-f','lavfi','-i','sine=frequency=520:duration=3','recording.wav'],{cwd:scratch});
    await exec('ffmpeg',['-v','error','-i','recording.wav','-af','atrim=start=0.1:end=0.8,asetpts=PTS-STARTPTS','clean.wav'],{cwd:scratch});
    fs.writeFileSync(path.join(scratch,'local.json'),JSON.stringify({clips:[
      {id:'a',local_path:'recording.wav',source:base+'/verified-pv',start_seconds:0.1,end_seconds:0.8,text:'whole line a',processed_path:'clean.wav',processing:'Fixture separation, timing preserved'},
      {id:'b',local_path:'recording.wav',source:base+'/verified-pv',start_seconds:1.2,end_seconds:2.1,text:'whole line b'}]}));
    const localPlan={name:'fallback',character:'Fixture',variant:'base',language:'Japanese',clips:[
      {id:'a',label:'first',reason:'Character interval'},{id:'b',label:'second',reason:'Character interval'}],packs:[
      {name:'neutral',ids:['a','b'],target_seconds:2,gap_seconds:0.1,pad_to_target:true},
      {name:'expressive',ids:['a'],purpose:'expressive',format:'mp3'}]};
    fs.writeFileSync(path.join(scratch,'local-plan.json'),JSON.stringify(localPlan));
    const localArgs=['build','--catalog','local.json','--selection','local-plan.json','--out','local-package'];
    await cli(...localArgs);
    const local=JSON.parse(fs.readFileSync(path.join(scratch,'local-package/sources.json')));
    assert(Math.abs(local.collection.content_seconds-1.6)<0.001);
    assert(Math.abs(local.processed.content_seconds-0.7)<0.001);
    assert(Math.abs(local.assemblies[0].padding_seconds-0.3)<0.001);
    assert(Math.abs(local.assemblies[0].duration_seconds-2)<0.001);
    assert.equal(local.assemblies[0].segments[1].source_in_seconds,1.2);
    assert.deepEqual(local.overlapping_packs[0].clip_ids,['a']);
    assert.equal(local.clips[0].text,'whole line a');
    assert.equal(local.fish.voice_id,null);
    assert.deepEqual(fs.readFileSync(path.join(scratch,'local-package',local.clips[0].file)),fs.readFileSync(path.join(scratch,'recording.wav')));
    await exec('unzip',['-t',path.join(scratch,'local-package/fallback-voice-samples.zip')]);
    localPlan.clips.push({id:'a',label:'duplicate',reason:'Invalid'});
    fs.writeFileSync(path.join(scratch,'local-plan.json'),JSON.stringify(localPlan));
    await mustFail([...localArgs.slice(0,-1),'invalid-local']);
    catalog.clips[1].source = base + '/bad.mp3';
    fs.writeFileSync(path.join(scratch, 'catalog.json'), JSON.stringify(catalog));
    await mustFail([...args.slice(0, -1), 'failed-package']);
    assert(!fs.existsSync(path.join(scratch, 'failed-package')));
    assert(!fs.readdirSync(scratch).some(f => f.startsWith('.voice-samples-')));
    plan.clips.push(plan.clips[0]);
    fs.writeFileSync(path.join(scratch, 'plan.json'), JSON.stringify(plan));
    await mustFail([...args.slice(0, -1), 'duplicate-package']);
    assert(!fs.existsSync(path.join(scratch, 'duplicate-package')));
    console.log('Passed: discovery/deduplication, mixed-format concatenation, byte-preserved originals, archive paths/integrity, overwrite protection, invalid-media cleanup, duplicate selection rejection; WAV whole-line targets, join/padding accounting, local intervals, full recordings, unprocessed/cleaned counterparts, pack overlap and handoff.');
  } finally {
    if (server) await new Promise(resolve => server.close(resolve));
    fs.rmSync(scratch, {recursive: true, force: true});
  }
})().catch(e => {console.error(e); process.exitCode = 1;});
