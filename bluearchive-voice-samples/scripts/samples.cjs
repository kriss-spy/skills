#!/usr/bin/env node
'use strict';
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {execFileSync} = require('node:child_process');

function run(cmd, args, options = {}) {
  try { return execFileSync(cmd, args, {encoding: 'utf8', timeout: 180000, maxBuffer: 8 * 1024 * 1024, ...options}); }
  catch (e) { throw new Error(`${cmd} failed: ${(e.stderr || e.message).toString().slice(0, 2000)}`); }
}
function httpUrl(value) {
  const url = new URL(value);
  if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) throw new Error('Expected an HTTP(S) URL without credentials');
  return url.href;
}
function download(url, dest) {
  run('curl', ['--location', '--fail', '--silent', '--show-error', '--proto', '=http,https', '--proto-redir', '=http,https',
    '--connect-timeout', '15', '--max-time', '60', '--retry', '1', '--retry-max-time', '90', httpUrl(url), '--output', dest]);
}
function readJson(file) { return JSON.parse(fs.readFileSync(file, 'utf8')); }
function writeJson(file, value) { fs.writeFileSync(file, JSON.stringify(value, null, 2) + '\n'); }
function unused(dest) { if (fs.existsSync(dest)) throw new Error(`Destination already exists: ${dest}`); }
function decode(text) {
  const entities = {amp:'&', quot:'"', apos:"'", lt:'<', gt:'>', nbsp:' '};
  return text.replace(/&(#x[\da-f]+|#\d+|amp|quot|apos|lt|gt|nbsp);/gi, (all, code) => {
    if (!code.startsWith('#')) return entities[code.toLowerCase()] ?? all;
    const n = code[1].toLowerCase() === 'x' ? parseInt(code.slice(2), 16) : Number(code.slice(1));
    return n >= 0 && n <= 0x10ffff ? String.fromCodePoint(n) : all;
  });
}
function inspect(opts) {
  const page = httpUrl(opts.url);
  const dest = path.resolve(opts.out);
  unused(dest);
  let scratch;
  try {
    let html;
    if (opts.html) html = fs.readFileSync(opts.html, 'utf8');
    else {
      scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'voice-catalog-'));
      const file = path.join(scratch, 'page.html');
      download(page, file);
      html = fs.readFileSync(file, 'utf8');
    }
    const clips = [], seen = new Set();
    const rows = [...html.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)].map(m => m[1]);
    for (const row of rows) {
      const text = decode(row.replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ').trim();
      for (const match of row.matchAll(/<source\b[^>]*\bsrc\s*=\s*["']([^"']+)["'][^>]*>/gi)) {
        const url = new URL(decode(match[1]), page);
        if (!/\.mp3$/i.test(url.pathname)) continue;
        const source = httpUrl(url.href);
        const id = decodeURIComponent(url.pathname.split('/').pop()).replace(/(?:\.(?:ogg|wav|flac))?\.mp3$/i, '');
        if (seen.has(id)) continue;
        seen.add(id);
        clips.push({id, source, text});
      }
    }
    if (!clips.length) throw new Error('No MP3 table entries found. Inspect the page structure or access response before proceeding.');
    fs.mkdirSync(path.dirname(dest), {recursive: true});
    fs.writeFileSync(dest, JSON.stringify({page, clips}, null, 2) + '\n', {flag: 'wx'});
    console.log(JSON.stringify({catalog: dest, count: clips.length}));
  } finally { if (scratch) fs.rmSync(scratch, {recursive: true, force: true}); }
}
function probe(file) {
  const info = JSON.parse(run('ffprobe', ['-v', 'error', '-show_entries',
    'format=duration,size:stream=codec_type,codec_name,sample_rate,channels', '-of', 'json', file]));
  const streams = info.streams.filter(s => s.codec_type === 'audio');
  if (streams.length !== 1) throw new Error(`Expected one audio stream: ${file}`);
  const duration = Number(info.format.duration);
  if (!(duration > 0 && Number.isFinite(duration))) throw new Error(`Invalid duration: ${file}`);
  run('ffmpeg', ['-v', 'error', '-xerror', '-i', file, '-map', '0:a:0', '-f', 'null', '-']);
  return {duration_seconds: duration, bytes: Number(info.format.size), ...streams[0], decoding: 'passed'};
}
function slug(value, label) {
  if (typeof value !== 'string' || !/^[a-z0-9][a-z0-9_-]{0,63}$/.test(value)) throw new Error(`Invalid ${label}: use a lowercase slug, max 64 characters`);
  return value;
}
// Assembly timing uses decoded PCM sample counts, not MP3 container estimates.
function pcm(stage, input, stem, start, end) {
  const file = path.join(stage, `${stem}.wav`);
  const args = ['-v', 'error', '-y', '-i', input];
  if (start !== undefined) args.push('-af', `atrim=start=${start}:end=${end},asetpts=PTS-STARTPTS`);
  args.push('-map', '0:a:0', '-ar', '44100', '-ac', '1', '-c:a', 'pcm_s16le', file);
  run('ffmpeg', args);
  const raw = execFileSync('ffmpeg', ['-v', 'error', '-i', file, '-f', 's16le', '-acodec', 'pcm_s16le', '-'], {maxBuffer: 256 * 1024 * 1024});
  return {file, raw, duration: raw.length / 2 / 44100};
}
function seconds(n, label, fallback=0) {
  n = n ?? fallback;
  if (typeof n !== 'number' || !Number.isFinite(n) || n < 0) throw new Error(`Invalid ${label}`);
  return n;
}
function assemble(stage, name, ids, clips, options={}) {
  const format = options.format ?? 'wav';
  if (!['wav', 'mp3'].includes(format)) throw new Error('format must be wav or mp3');
  const gap = Math.round(seconds(options.gap_seconds, 'gap_seconds') * 44100) / 44100;
  const target = seconds(options.target_seconds, 'target_seconds');
  const chosen = [], chunks = [], segments = [];
  let cursor = 0, content = 0;
  for (const id of ids) {
    if (chosen.length && target && cursor >= target) break;
    const c = clips.find(c => c.id === id);
    if (chosen.length && gap) { chunks.push(Buffer.alloc(Math.round(gap * 44100) * 2)); cursor += gap; }
    const decoded = c._pcm;
    chunks.push(decoded.raw);
    segments.push({clip_id:id, source:c.source, source_local:c.local_path ?? null,
      source_in_seconds:c.start_seconds ?? 0, source_out_seconds:c.end_seconds ?? decoded.duration,
      output_in_seconds:cursor, output_out_seconds:cursor + decoded.duration,
      processed_candidate:c.processed_file ?? null});
    chosen.push(id); cursor += decoded.duration; content += decoded.duration;
  }
  if (!chosen.length) throw new Error('An assembly needs at least one selected clip');
  const padding = options.pad_to_target ? Math.max(0, Math.round((target-cursor)*44100)/44100) : 0;
  if (padding) chunks.push(Buffer.alloc(Math.round(padding*44100)*2));
  const file = `${name}.${format}`;
  const raw = path.join(stage, `.${name}.pcm`);
  fs.writeFileSync(raw, Buffer.concat(chunks));
  run('ffmpeg', ['-v','error','-y','-f','s16le','-ar','44100','-ac','1','-i',raw,
    ...(format === 'wav' ? ['-c:a','pcm_s16le'] : ['-c:a','libmp3lame','-q:a','2']), path.join(stage,file)]);
  fs.unlinkSync(raw);
  return {file, purpose:options.purpose ?? 'conversational', clip_ids:chosen,
    content_seconds:content, join_seconds:gap*(chosen.length-1), padding_seconds:padding,
    target_seconds:target || null, segments,
    processing:'Natural speed; complete selected intervals, 44.1 kHz mono PCM assembly; no speech truncation',
    duration_note:'Content includes internal silence; it is not measured voiced or unique speech duration.',
    ...probe(path.join(stage,file))};
}
function build(opts) {
  const catalog = readJson(opts.catalog), plan = readJson(opts.selection);
  const base = path.dirname(path.resolve(opts.catalog));
  const name = slug(plan.name, 'name');
  if (!Array.isArray(catalog.clips) || !Array.isArray(plan.clips) || !plan.clips.length) throw new Error('Catalog and nonempty selection clips are required');
  if (typeof plan.language !== 'string' || !plan.language.trim()) throw new Error('Selection language is required');
  const chosen = [], seen = new Set(), sources = new Set(), labels = new Set();
  for (const choice of plan.clips) {
    const matches = catalog.clips.filter(c => c.id === choice.id);
    if (matches.length !== 1 || seen.has(choice.id)) throw new Error(`Missing, ambiguous, or duplicate selection ID: ${choice.id}`);
    const item = matches[0], label = slug(choice.label, 'clip label');
    const local = item.local_path ? path.resolve(base,item.local_path) : null;
    const source = item.source ? httpUrl(item.source) : null;
    if (!local && !source) throw new Error('Each catalog clip needs source URL or local_path');
    if (local && (!Number.isFinite(item.start_seconds) || !Number.isFinite(item.end_seconds) || item.start_seconds < 0 || item.end_seconds <= item.start_seconds)) throw new Error('Local character intervals need explicit start_seconds/end_seconds');
    const key = local ? `${local}:${item.start_seconds}:${item.end_seconds}` : source;
    if (sources.has(key) || labels.has(label)) throw new Error(`Repeated source interval or label: ${choice.id}`);
    if (typeof choice.reason !== 'string' || !choice.reason.trim()) throw new Error(`Selection reason is required: ${choice.id}`);
    if (item.processed_path && (!local || !item.processing)) throw new Error('Processed interval needs local original and processing notes');
    seen.add(choice.id); sources.add(key); labels.add(label);
    chosen.push({...item, source, local_path:local, label, reason:choice.reason});
  }
  function idsValid(ids) {
    if (!Array.isArray(ids) || new Set(ids).size !== ids.length || ids.some(id => !seen.has(id))) throw new Error('Assembly IDs must be unique selected IDs');
  }
  idsValid(plan.starter_ids ?? []);
  const packs = plan.packs ?? ((plan.starter_ids ?? []).length ? [{name:'starter', ids:plan.starter_ids, ...plan.assembly}] : []);
  const packNames = new Set();
  for (const pack of packs) { slug(pack.name,'pack name'); idsValid(pack.ids); if(packNames.has(pack.name)) throw new Error('Duplicate pack name'); packNames.add(pack.name); }
  const dest = path.resolve(opts.out);
  unused(dest);
  fs.mkdirSync(path.dirname(dest), {recursive:true});
  const stage = fs.mkdtempSync(path.join(path.dirname(dest),'.voice-samples-'));
  try {
    fs.mkdirSync(path.join(stage,'originals'));
    fs.mkdirSync(path.join(stage,'intervals'));
    const recordings = new Map();
    const clips = chosen.map((choice,i) => {
      const stem = `${String(i+1).padStart(2,'0')}_${choice.label}`;
      let file, input;
      if (choice.local_path) {
        if (!recordings.has(choice.local_path)) {
          const recording = `originals/recording-${recordings.size+1}${path.extname(choice.local_path)}`;
          fs.copyFileSync(choice.local_path,path.join(stage,recording));
          recordings.set(choice.local_path,recording);
        }
        file = recordings.get(choice.local_path); input = path.join(stage,file);
        const info = probe(input);
        if (choice.end_seconds > info.duration_seconds + 0.001) throw new Error('Interval extends past the original recording');
      } else {
        const ext = path.extname(new URL(choice.source).pathname).toLowerCase();
        if (!['.mp3','.wav','.flac','.ogg','.m4a'].includes(ext)) throw new Error('Use a direct supported audio URL');
        file = `originals/${stem}${ext}`; input = path.join(stage,file);
        download(choice.source,input);
      }
      const original = probe(input);
      const decoded = pcm(stage,input,`intervals/${stem}`,choice.local_path ? choice.start_seconds : undefined,choice.end_seconds);
      const clip = {...choice, file, original_duration_seconds:original.duration_seconds,
        interval_file:`intervals/${stem}.wav`, duration_seconds:decoded.duration, _pcm:decoded};
      if (choice.processed_path) {
        const processed = pcm(stage,path.resolve(base,choice.processed_path),`intervals/${stem}-processed`);
        if (Math.abs(processed.duration-decoded.duration)>0.1) throw new Error('Processed interval must preserve original interval timing; document/rebuild matching intervals');
        clip.processed_file = `intervals/${stem}-processed.wav`;
        clip._processed_pcm = processed;
      }
      return clip;
    });
    // Complete selected character collection is always available for comparison/reprocessing.
    const collection = assemble(stage,`${name}-character-unprocessed`,clips.map(c=>c.id),clips,{purpose:'complete selected character collection'});
    const assemblies = packs.map(pack => ({name:pack.name, ...assemble(stage,`${name}-${pack.name}`,pack.ids,clips,pack)}));
    const processedClips = clips.filter(c=>c._processed_pcm).map(c=>({...c,_pcm:c._processed_pcm}));
    const processed = processedClips.length ? assemble(stage,`${name}-cleaned-reference`,processedClips.map(c=>c.id),processedClips,{purpose:'processed candidate; compare against unprocessed collection'}) : null;
    const overlaps = assemblies.flatMap((a,i)=>assemblies.slice(i+1).map(b=>({packs:[a.name,b.name],clip_ids:a.clip_ids.filter(id=>b.clip_ids.includes(id))}))).filter(o=>o.clip_ids.length);
    const publicClips = clips.map(({_pcm,_processed_pcm,...c})=>c);
    const manifest = {schema_version:2, page:catalog.page ?? null, name, character:plan.character ?? name,
      variant:plan.variant ?? 'unspecified', language:plan.language, identity_notes:plan.identity_notes ?? '',
      created_at:new Date().toISOString(), listening_review:'not_performed',
      total_original_seconds:clips.reduce((n,c)=>n+c.duration_seconds,0),
      duration_note:'Selected clip duration, including internal silence. Overlapping intervals/packs are not additional unique voiced material.',
      clips:publicClips, collection, processed, assemblies, overlapping_packs:overlaps,
      starter:assemblies.find(a=>a.name==='starter') ?? assemblies[0] ?? null,
      fish:{voice_id:null, identity_verified:false, target_language_tests:[]}};
    writeJson(path.join(stage,'sources.json'),manifest);
    fs.writeFileSync(path.join(stage,'README.txt'),[
      `${name} (${plan.language})`,
      'Originals: complete downloaded audio/full local recordings, byte-preserved.',
      'Character collection: complete selected character intervals, unprocessed apart from PCM resampling.',
      'Cleaned reference: separately supplied processed intervals, if present; compare speech preservation.',
      'Content duration includes internal silence. Gaps/padding are reported separately in sources.json.',
      'Whole lines at natural speed; a target may be exceeded or missed. Listening review not performed.',
      ...[collection,processed,...assemblies].filter(Boolean).map(a=>`${a.file}: ${a.content_seconds.toFixed(3)}s content + ${a.join_seconds.toFixed(3)}s joins + ${a.padding_seconds.toFixed(3)}s padding`),
      'See sources.json for identity, transcripts, source/output intervals, processing, overlap and optional verified Fish handoff.'
    ].join('\n')+'\n');
    // PCM buffers are internal only; no scratch media enters the package.
    const archive = `${name}-voice-samples.zip`;
    run('zip',['-qr',archive,'sources.json','README.txt','originals','intervals',collection.file,
      ...new Set([processed,...assemblies].filter(Boolean).map(a=>a.file))],{cwd:stage});
    unused(dest); fs.renameSync(stage,dest);
    console.log(JSON.stringify({directory:dest,archive:path.join(dest,archive),count:clips.length,
      total_original_seconds:manifest.total_original_seconds,starter_seconds:manifest.starter?.duration_seconds ?? null},null,2));
  } finally { if(fs.existsSync(stage)) fs.rmSync(stage,{recursive:true,force:true}); }
}
function main() {
  const [command, ...args] = process.argv.slice(2);
  if (!command || command === '--help' || args.includes('--help')) {
    console.log('Usage:\n  samples.cjs inspect --url PAGE --out CATALOG.json [--html SAVED_PAGE.html]\n  samples.cjs build --catalog CATALOG.json --selection PLAN.json --out NEW_DIRECTORY\n\nCatalog: {page, clips:[{id, source, text}]}\nPlan: {name, language, clips:[{id, label, reason}], starter_ids?:[id], assembly?:{format, target_seconds, gap_seconds, pad_to_target}, packs?:[{name, ids, purpose, ...assemblyOptions}]}\nRequires Node 18+, curl, ffprobe, ffmpeg, zip. Existing destinations are never intentionally overwritten.');
    return;
  }
  const allowed = command === 'inspect' ? ['url', 'out', 'html'] : command === 'build' ? ['catalog', 'selection', 'out'] : null;
  if (!allowed) throw new Error(`Unknown command: ${command}`);
  const opts = {};
  for (let i = 0; i < args.length; i += 2) {
    const key = args[i].replace(/^--/, '');
    if (!args[i].startsWith('--') || !allowed.includes(key) || !args[i + 1] || Object.hasOwn(opts, key)) throw new Error(`Invalid argument: ${args[i]}`);
    opts[key] = args[i + 1];
  }
  for (const key of allowed.filter(k => k !== 'html')) if (!opts[key]) throw new Error(`Missing --${key}`);
  if (command === 'inspect') inspect(opts); else build(opts);
}
try { main(); } catch (e) { console.error(`Error: ${e.message}`); process.exitCode = 1; }
