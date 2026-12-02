// Files dropped, pasted or picked into a chat: saved safely, and made into something Claude's Read tool can open.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const cp = require('node:child_process');
const attach = require('../attach.js');

const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), 'kestrel-attach-'));
const has = cmd => { try { cp.execFileSync('which', [cmd], { stdio: 'ignore' }); return true; } catch { return false; } };
function zipDir(dir, out, files) { // build an Office-style zip from XML strings
  for (const [name, body] of Object.entries(files)) { fs.mkdirSync(path.dirname(path.join(dir, name)), { recursive: true }); fs.writeFileSync(path.join(dir, name), body); }
  cp.execFileSync('zip', ['-qr', out, '.'], { cwd: dir });
  return out;
}

test('an upload is saved under the uploads folder with a safe name, never outside it', () => {
  const d = tmp();
  const f = attach.saveUpload(d, '../../etc/passwd', Buffer.from('hello').toString('base64'));
  assert.ok(f.startsWith(d + path.sep) && path.basename(f) === 'passwd' && fs.readFileSync(f, 'utf8') === 'hello');
  const g = attach.saveUpload(d, 'Q3 plan (final).docx', Buffer.from('x').toString('base64'));
  assert.equal(path.basename(g), 'Q3 plan (final).docx');
  assert.throws(() => attach.saveUpload(d, 'empty.txt', ''), /empty/);
});

test('text, images and PDFs go to Claude as they are; unknown binaries go with a note', () => {
  const d = tmp();
  const txt = path.join(d, 'notes.md'); fs.writeFileSync(txt, '# hi');
  assert.deepEqual(attach.prepare(txt), { read: txt, note: '' });
  const png = path.join(d, 'shot.png'); fs.writeFileSync(png, Buffer.from([0x89, 0x50, 0x4e, 0x47, 0, 0]));
  assert.equal(attach.prepare(png).read, png);
  const bin = path.join(d, 'blob.dat'); fs.writeFileSync(bin, Buffer.from([0, 1, 2, 0, 255]));
  const r = attach.prepare(bin);
  assert.equal(r.read, null); assert.match(r.note, /can't open/);
  assert.match(attach.promptLine({ kind: 'file', path: bin, label: 'blob.dat', ...r }), /blob\.dat \(a \.dat file Claude can't open/);
});

test('a spreadsheet becomes rows of text, with every sheet named', { skip: !has('zip') || !has('unzip') }, () => {
  const d = tmp();
  const x = zipDir(path.join(d, 'x'), path.join(d, 'leads.xlsx'), {
    'xl/workbook.xml': '<workbook><sheets><sheet name="Leads" sheetId="1"/><sheet name="Notes" sheetId="2"/></sheets></workbook>',
    'xl/sharedStrings.xml': '<sst><si><t>Name</t></si><si><t>Brand</t></si><si><t>Ishit &amp; co</t></si></sst>',
    'xl/worksheets/sheet1.xml': '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
      + '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="C2"><v>42</v></c></row></sheetData></worksheet>',
    'xl/worksheets/sheet2.xml': '<worksheet><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>call, then DM</t></is></c></row></sheetData></worksheet>',
  });
  const r = attach.prepare(x);
  assert.match(r.note, /spreadsheet/);
  assert.equal(fs.readFileSync(r.read, 'utf8'), '## Sheet: Leads\nName,Brand\nIshit & co,,42\n## Sheet: Notes\n"call, then DM"');
  assert.match(attach.promptLine({ kind: 'file', path: x, label: 'leads.xlsx', ...r }), /leads\.xlsx, spreadsheet converted.*Read the text at .*leads\.xlsx\.csv\.txt/);
});

test('slides become text, slide by slide, with speaker notes', { skip: !has('zip') || !has('unzip') }, () => {
  const d = tmp();
  const x = zipDir(path.join(d, 'p'), path.join(d, 'pitch.pptx'), {
    'ppt/slides/slide1.xml': '<p:sld><a:p><a:r><a:t>Pigeon</a:t></a:r></a:p><a:p><a:r><a:t>Reddit for D2C</a:t></a:r></a:p></p:sld>',
    'ppt/slides/slide2.xml': '<p:sld><a:p><a:r><a:t>Pricing</a:t></a:r></a:p></p:sld>',
    'ppt/notesSlides/notesSlide2.xml': '<p:notes><a:p><a:r><a:t>say the number slowly</a:t></a:r></a:p></p:notes>',
  });
  assert.equal(fs.readFileSync(attach.prepare(x).read, 'utf8'), '## Slide 1\nPigeon\nReddit for D2C\n\n## Slide 2\nPricing\n[Notes] say the number slowly');
});

test('a Word document becomes text on macOS', { skip: process.platform !== 'darwin' }, () => {
  const d = tmp();
  const src = path.join(d, 'brief.txt'); fs.writeFileSync(src, 'Client brief: shampoo, India, 25-34.');
  cp.execFileSync('textutil', ['-convert', 'docx', '-output', path.join(d, 'brief.docx'), src]);
  const r = attach.prepare(path.join(d, 'brief.docx'));
  assert.match(r.note, /converted from \.docx/);
  assert.match(fs.readFileSync(r.read, 'utf8'), /Client brief: shampoo, India, 25-34\./);
});

test('a file that fails to convert still goes along, with why', () => {
  const d = tmp();
  const bad = path.join(d, 'broken.xlsx'); fs.writeFileSync(bad, 'not a zip');
  const r = attach.prepare(bad);
  assert.equal(r.read, null); assert.match(r.note, /couldn't be converted/);
});

test('a clicked image chip shows the image itself, or its PNG copy; other files are not images to show', () => {
  const d = tmp();
  const png = path.join(d, 'shot.png'); fs.writeFileSync(png, Buffer.from([0x89, 0x50, 0x4e, 0x47]));
  assert.equal(attach.viewable(png), png);
  assert.equal(attach.dataUrl(png), 'data:image/png;base64,iVBORw==');
  const heic = path.join(d, 'photo.heic'); fs.writeFileSync(heic, 'x');
  assert.equal(attach.viewable(heic, png), png); // its converted copy
  assert.equal(attach.viewable(heic), null);
  const doc = path.join(d, 'brief.docx'); fs.writeFileSync(doc, 'x');
  assert.equal(attach.viewable(doc, doc + '.txt'), null);
  assert.equal(attach.viewable(path.join(d, 'gone.png')), null);
});
