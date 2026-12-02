// Files people attach to a Kestrel chat (dropped, pasted or picked), made readable for Claude.
// Claude's Read tool opens text, images and PDFs itself. Office and other document formats are turned into a text copy next to
// the file first (textutil for Word/RTF/HTML on macOS; the XML inside .xlsx/.pptx/.odt/... read straight out of the zip), and
// Claude is pointed at that copy. Anything it can't read still goes along, with a note saying so.
const fs = require('fs');
const path = require('path');
const cp = require('child_process');

const MAX_BYTES = 30 * 1024 * 1024;
const READS_ITSELF = new Set(['png', 'jpg', 'jpeg', 'gif', 'webp', 'pdf', 'ipynb', 'svg']);
const TEXTUTIL = new Set(['doc', 'docx', 'rtf', 'rtfd', 'odt', 'html', 'htm', 'webarchive', 'wordml']);
const SHEETS = new Set(['xlsx', 'xlsm']);
const SLIDES = new Set(['pptx']);
const OPEN_DOC = new Set(['ods', 'odp']);
const IMAGES_TO_PNG = new Set(['heic', 'heif', 'tiff', 'tif', 'bmp']);
const BINARY = new Set(['zip', 'gz', 'tar', 'rar', '7z', 'dmg', 'exe', 'mp4', 'mov', 'avi', 'mkv', 'mp3', 'wav', 'm4a', 'aac', 'key', 'numbers', 'pages', 'psd', 'ai', 'sketch', 'fig']);

const ext = p => path.extname(p).slice(1).toLowerCase();

// A dropped or pasted file's bytes, saved under `dir` with a name that never clashes or escapes the folder.
function saveUpload(dir, name, base64) {
  const buf = Buffer.from(String(base64 || ''), 'base64');
  if (!buf.length) throw new Error(`${name || 'That file'} is empty.`);
  if (buf.length > MAX_BYTES) throw new Error(`${name} is ${(buf.length / 1048576).toFixed(0)} MB; the limit is ${MAX_BYTES / 1048576} MB.`);
  const clean = path.basename(String(name || 'file')).replace(/[^\w.\- ()]+/g, '_').replace(/^\.+/, '').slice(-120) || 'file';
  const sub = path.join(dir, `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`);
  fs.mkdirSync(sub, { recursive: true });
  const file = path.join(sub, clean);
  fs.writeFileSync(file, buf);
  return file;
}

function run(cmd, args) {
  return cp.execFileSync(cmd, args, { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024, stdio: ['ignore', 'pipe', 'ignore'], timeout: 60000 });
}
const unzipList = file => run('unzip', ['-Z1', file]).split('\n').filter(Boolean);
const unzipText = (file, member) => run('unzip', ['-p', file, member]);
const xmlText = s => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&#(\d+);/g, (_, n) => String.fromCodePoint(+n)).replace(/&amp;/g, '&');
const natural = (a, b) => a.localeCompare(b, undefined, { numeric: true });

// .xlsx: every sheet as CSV-ish rows (shared strings and inline strings resolved, formulas' cached values).
function xlsxText(file) {
  const names = unzipList(file);
  const shared = [];
  if (names.includes('xl/sharedStrings.xml')) {
    for (const si of unzipText(file, 'xl/sharedStrings.xml').match(/<si>[\s\S]*?<\/si>/g) || []) {
      shared.push(xmlText((si.match(/<t[^>]*>([\s\S]*?)<\/t>/g) || []).map(t => t.replace(/<[^>]+>/g, '')).join('')));
    }
  }
  let titles = [];
  if (names.includes('xl/workbook.xml')) titles = [...unzipText(file, 'xl/workbook.xml').matchAll(/<sheet [^>]*name="([^"]*)"/g)].map(m => xmlText(m[1]));
  const sheets = names.filter(n => /^xl\/worksheets\/sheet\d+\.xml$/.test(n)).sort(natural);
  const col = ref => { let n = 0; for (const ch of ref.replace(/\d+/g, '')) n = n * 26 + ch.charCodeAt(0) - 64; return n - 1; };
  const out = [];
  sheets.forEach((s, i) => {
    out.push(`## Sheet: ${titles[i] || path.basename(s, '.xml')}`);
    for (const row of unzipText(file, s).match(/<row[\s\S]*?<\/row>/g) || []) {
      const cells = [];
      for (const c of row.match(/<c [^>]*?(?:\/>|>[\s\S]*?<\/c>)/g) || []) {
        const ref = (c.match(/ r="([A-Z]+\d+)"/) || [])[1];
        const t = (c.match(/ t="(\w+)"/) || [])[1];
        const v = (c.match(/<v>([\s\S]*?)<\/v>/) || [])[1];
        const inl = (c.match(/<is>[\s\S]*?<\/is>/) || [])[0];
        let val = t === 's' ? shared[+v] : t === 'inlineStr' && inl ? xmlText(inl.replace(/<[^>]+>/g, '')) : v != null ? xmlText(v) : '';
        if (val == null) val = '';
        cells[ref ? col(ref) : cells.length] = /[",\n]/.test(val) ? `"${val.replace(/"/g, '""')}"` : val;
      }
      if (cells.some(x => x)) out.push(Array.from(cells, x => x || '').join(','));
    }
  });
  return out.join('\n');
}

// .pptx: each slide's text, then its speaker notes.
function pptxText(file) {
  const names = unzipList(file);
  const grab = m => (unzipText(file, m).match(/<a:p>[\s\S]*?<\/a:p>/g) || [])
    .map(p => xmlText((p.match(/<a:t>([\s\S]*?)<\/a:t>/g) || []).map(t => t.replace(/<[^>]+>/g, '')).join(''))).filter(Boolean).join('\n');
  return names.filter(n => /^ppt\/slides\/slide\d+\.xml$/.test(n)).sort(natural).map((s, i) => {
    const notes = `ppt/notesSlides/notesSlide${s.match(/(\d+)\.xml$/)[1]}.xml`;
    return `## Slide ${i + 1}\n${grab(s)}${names.includes(notes) ? `\n[Notes] ${grab(notes)}` : ''}`;
  }).join('\n\n');
}

// .ods/.odp (and .odt where textutil is missing): content.xml with paragraphs and table cells kept apart.
function openDocText(file) {
  return xmlText(unzipText(file, 'content.xml').replace(/<\/(text:p|text:h|table:table-row|draw:page)>/g, '\n')
    .replace(/<\/table:table-cell>/g, '\t').replace(/<[^>]+>/g, '')).replace(/\t+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
}

function looksLikeText(file) {
  const fd = fs.openSync(file, 'r');
  try {
    const b = Buffer.alloc(8192), n = fs.readSync(fd, b, 0, b.length, 0);
    if (b.subarray(0, n).includes(0)) return false;
    try { new TextDecoder('utf-8', { fatal: true }).decode(b.subarray(0, Math.max(0, n - 4))); return true; } catch { return false; }
  } finally { fs.closeSync(fd); }
}

// What Claude should read for this file: { read: path, note } (read === file when Read can open it as it is).
function prepare(file) {
  const e = ext(file);
  const write = (text, suffix = '.txt') => {
    const out = file + suffix;
    fs.writeFileSync(out, text.trim() ? text : '(no text found in this file)');
    return out;
  };
  try {
    if (READS_ITSELF.has(e)) return { read: file, note: '' };
    if (TEXTUTIL.has(e) && process.platform === 'darwin') {
      const out = file + '.txt';
      run('textutil', ['-convert', 'txt', '-output', out, file]);
      return { read: out, note: `converted from .${e} to text` };
    }
    if (SHEETS.has(e)) return { read: write(xlsxText(file), '.csv.txt'), note: 'spreadsheet converted to rows of text' };
    if (SLIDES.has(e)) return { read: write(pptxText(file)), note: 'slides converted to text' };
    if (OPEN_DOC.has(e) || e === 'odt') return { read: write(openDocText(file)), note: `converted from .${e} to text` };
    if (IMAGES_TO_PNG.has(e) && process.platform === 'darwin') {
      const out = file + '.png';
      run('sips', ['-s', 'format', 'png', file, '--out', out]);
      return { read: out, note: `converted from .${e} to PNG` };
    }
    if (!BINARY.has(e) && looksLikeText(file)) return { read: file, note: '' };
    return { read: null, note: `a .${e || 'binary'} file Claude can't open; it can only see its name` };
  } catch (err) {
    return { read: null, note: `couldn't be converted (${String(err.message || err).split('\n')[0].slice(0, 120)}); Claude can only see its name` };
  }
}

// An attachment for the chat from a file on disk: { kind: 'file', path, label, read, note }.
function fileAttachment(file, label) {
  return { kind: 'file', path: file, label: label || path.basename(file), ...prepare(file) };
}

// How an attached file is described to Claude in the message.
function promptLine(a) {
  if (a.read === undefined || a.read === a.path) return `- File: ${a.path} (read it with the Read tool)`;
  if (a.read) return `- File: ${a.label}, ${a.note}. Read the text at ${a.read} with the Read tool (the original is ${a.path}).`;
  return `- File: ${a.label} (${a.note}).`;
}

const IMAGE_TYPES = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif', webp: 'image/webp', svg: 'image/svg+xml', bmp: 'image/bmp' };

// The image file to show for an attachment, or null if it isn't an image the panel can show (a HEIC shows its PNG copy).
function viewable(file, read) {
  for (const f of [read, file]) if (f && IMAGE_TYPES[ext(f)] && fs.existsSync(f)) return f;
  return null;
}

// An image as a data: URL for the panel's viewer (the panel may only load images from data: and its own media folder).
function dataUrl(file) {
  const size = fs.statSync(file).size;
  if (size > MAX_BYTES) throw new Error(`it's over ${MAX_BYTES / 1048576} MB`);
  return `data:${IMAGE_TYPES[ext(file)]};base64,${fs.readFileSync(file).toString('base64')}`;
}

module.exports = { MAX_BYTES, saveUpload, prepare, fileAttachment, promptLine, xlsxText, pptxText, viewable, dataUrl };
