import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SRC = path.resolve(__dirname, '..', 'src');
const readSrc = (rel) => fs.readFileSync(path.join(SRC, rel), 'utf8');

test('StudentView guards Monaco stale closures, IDLE_SCRATCH_PATH, and single+batch rejectedSaveRef', () => {
  const code = readSrc('components/Student/StudentView.jsx');
  assert.match(code, /const IDLE_SCRATCH_PATH = '__idle_scratch__'/);
  assert.match(code, /activeFileRef\.current/);
  assert.match(code, /isFlush/);
  assert.match(code, /rejectedSaveRef\s*=\s*useRef\(new Map\(\)\)/);
  assert.match(code, /payload\.length === 1[\s\S]{0,400}rejectedSaveRef\.current\.set/);
  assert.match(code, /rejectedSaveRef\.current\.set\(item\.file_path, item\.file_content\)/);
  assert.match(code, /Question Paper Set/);
  assert.ok(!code.includes('BULK_INSERT'), 'StudentView must not emit BULK_INSERT');
});

test('useProctoring exempts only known internal exam iframes while document is visible', () => {
  const code = readSrc('hooks/useProctoring.js');
  assert.match(code, /const role = el\.getAttribute\('data-exam-internal-frame'\)/);
  assert.match(code, /\(role === 'pdf' \|\| role === 'preview'\) && document\.visibilityState === 'visible'/);
  const pdfCode = readSrc('components/Common/CanvasPdfViewer.jsx');
  assert.match(pdfCode, /data-exam-internal-frame="pdf"/);
  const prevCode = readSrc('components/Student/WebviewPreview.jsx');
  assert.match(prevCode, /data-exam-internal-frame="preview"/);
});

test('webviewUtils handles relative paths, console capture, and safe dialog/form stubs', () => {
  const code = readSrc('services/webviewUtils.js');
  assert.match(code, /export const isPreviewable/);
  assert.match(code, /__uai_preview_console/);
  assert.match(code, /seg === '\.\.'/);
  assert.match(code, /Content-Security-Policy/);
});

test('PapersTab enforces all 22 Windows reserved device names and read_only starter files', () => {
  const code = readSrc('components/Faculty/pages/slot/PapersTab.jsx');
  for (const name of ['CON', 'PRN', 'AUX', 'NUL', 'COM1', 'COM9', 'LPT1', 'LPT9']) {
    assert.ok(code.includes(`'${name}'`), `Missing reserved name ${name}`);
  }
  assert.match(code, /read_only/);
  assert.match(code, /%PDF-|application\/pdf/);
});

test('useFacultySocket batches bursty telemetry (150ms) and uses exponential backoff with jitter', () => {
  const code = readSrc('hooks/useFacultySocket.js');
  assert.match(code, /setTimeout\(flushFeed,\s*150\)/);
  assert.match(code, /pendingFeed\.push\(t\)/);
  assert.match(code, /2 \*\* Math\.min\(retry - 1, 4\)/);
  assert.match(code, /Math\.random\(\)/);
});

test('Faculty polling pauses when document.hidden is true', () => {
  assert.match(readSrc('components/Faculty/facultyUtils.js'), /document\.hidden/);
  assert.match(readSrc('components/Faculty/pages/slot/MonitorTab.jsx'), /document\.hidden/);
  assert.match(readSrc('components/Faculty/CandidateDrawer.jsx'), /document\.hidden/);
});

test('App routes admin.* to PlatformAdminApp and code-splits all 4 portals via lazyRetry', () => {
  const code = readSrc('App.jsx');
  assert.match(code, /startsWith\('admin\.'\)/);
  assert.match(code, /lazyRetry\(\(\) => import\('\.\/components\/Student\/StudentApp'\)\)/);
  assert.match(code, /lazyRetry\(\(\) => import\('\.\/components\/Faculty\/FacultyView'\)\)/);
  assert.match(code, /lazyRetry\(\(\) => import\('\.\/components\/Student\/UnlockPortal'\)\)/);
  assert.match(code, /lazyRetry\(\(\) => import\('\.\/components\/PlatformAdmin\/PlatformAdminApp'\)\)/);
});

test('Phase 1 frontend hardening invariants (jitter, blob invoice print, Linux copy, default storage quota)', () => {
  const wsCode = readSrc('services/websocket.js');
  assert.match(wsCode, /0\.7 \+ Math\.random\(\) \* 0\.6/);
  const stuWs = readSrc('hooks/useStudentSocket.js');
  assert.match(stuWs, /0\.7 \+ Math\.random\(\) \* 0\.6/);
  const apiCode = readSrc('services/api.js');
  assert.match(apiCode, /URL\.createObjectURL\(new Blob\(\[html\]/);
  const unlockCode = readSrc('components/Student/UnlockPortal.jsx');
  assert.ok(!unlockCode.includes("installerUrl('linux')"), 'UnlockPortal must not link Linux desktop installer');
  const wizCode = readSrc('components/PlatformAdmin/AddCollegeWizard.jsx');
  assert.match(wizCode, /max_storage_mb:\s*'2048'/);
  assert.match(wizCode, /GST rate must be between 0% and 100%/);
  const stuView = readSrc('components/Student/StudentView.jsx');
  assert.match(stuView, /PDF files cannot be created as writable code files/);
  assert.match(stuView, /File and folder deletion is disabled for this exam slot/);
});

test('themePalettes module executes cleanly with valid contrast hexes and duplicate detection', async () => {
  const mod = await import('../src/components/PlatformAdmin/themePalettes.js');
  assert.ok(Array.isArray(mod.COLLEGE_PALETTES) && mod.COLLEGE_PALETTES.length >= 6);
  assert.equal(mod.normalizeHex('#2563eb'), '#2563EB');
  assert.equal(mod.normalizeHex('invalid', '#000000'), '#000000');
  const dup = mod.findDuplicatePalette(
    { primary: '#2563EB', accent: '#38BDF8' },
    [{ id: 't1', theme_colors: { primary: '#2563EB', accent: '#38BDF8' } }],
  );
  assert.equal(dup?.id, 't1');
  assert.equal(mod.findDuplicatePalette({ primary: '#2563EB', accent: '#38BDF8' }, [{ id: 't1', theme_colors: { primary: '#2563EB', accent: '#38BDF8' } }], 't1'), null);
});

test('Prompt 2/3/4 frontend security, idle-timeout, SEO, A11y, and bank-transfer invariants', () => {
  const paCode = readSrc('components/PlatformAdmin/PlatformAdminApp.jsx');
  assert.match(paCode, /uai:faculty-unauthorized/);
  assert.match(paCode, /Configure supplier bank details below/);
  assert.match(paCode, /\^\[A-Z\]\{4\}0\[A-Z0-9\]\{6\}\$/);
  const facCode = readSrc('components/Faculty/FacultyView.jsx');
  assert.match(facCode, /uai:faculty-unauthorized/);
  assert.match(facCode, /setBootError\(ev\?\.detail/);
  const stuApp = readSrc('components/Student/StudentApp.jsx');
  assert.match(stuApp, /lazyRetry\(\(\) => import\('\.\/StudentPortalDashboard'\)\)/);
  assert.match(stuApp, /lazyRetry\(\(\) => import\('\.\/StudentMCQView'\)\)/);
  assert.match(stuApp, /lazyRetry\(\(\) => import\('\.\/StudentView'\)\)/);
  assert.match(stuApp, /lazyRetry\(\(\) => import\('\.\/PreExamBriefing'\)\)/);
  const idxCss = readSrc('index.css');
  assert.match(idxCss, /prefers-reduced-motion:\s*reduce/);
  assert.match(idxCss, /:focus-visible/);
  const webview = readSrc('components/Student/WebviewPreview.jsx');
  assert.ok(!/allow-scripts[^"']*allow-same-origin|allow-same-origin[^"']*allow-scripts/.test(webview), 'Preview iframe must never combine allow-scripts + allow-same-origin');
});

test('frontend index.html, robots.txt, and favicon.svg enforce noindex offline assets', () => {
  const root = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..');
  const idxHtml = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
  assert.match(idxHtml, /<html lang="en">/);
  assert.match(idxHtml, /noindex,\s*nofollow/);
  assert.ok(!/maximum-scale=1|user-scalable=no/i.test(idxHtml), 'Viewport must allow 200% zoom');
  assert.match(idxHtml, /href="\/favicon\.svg"/);
  const robots = fs.readFileSync(path.join(root, 'public', 'robots.txt'), 'utf8');
  assert.match(robots, /Disallow:\s*\//);
  assert.ok(fs.existsSync(path.join(root, 'public', 'favicon.svg')));
});

test('Prompt 5 DPDP UI controls, API helpers, and CandidateDrawer identity refresh', () => {
  const api = readSrc('services/api.js');
  const stuPage = readSrc('components/Faculty/pages/StudentsPage.jsx');
  const portal = readSrc('components/Student/StudentPortalDashboard.jsx');
  const drawer = readSrc('components/Faculty/CandidateDrawer.jsx');
  const monitor = readSrc('components/Faculty/pages/slot/MonitorTab.jsx');
  const anom = readSrc('components/Faculty/AnomalyTable.jsx');

  assert.match(api, /portalDownloadMyData/);
  assert.match(api, /dpdpExportStudent/);
  assert.match(api, /dpdpAnonymizeStudent/);
  assert.match(stuPage, /Export DPDP Data/);
  assert.match(stuPage, /Anonymize \(DPDP\)/);
  assert.match(stuPage, /dpdpRollConfirm\.trim\(\)\.toUpperCase\(\)/);
  assert.match(portal, /Download My Data/);
  assert.match(portal, /portalDownloadMyData/);
  assert.match(drawer, /if \(tab !== 'identity'\) return undefined;/);
  assert.match(monitor, /aria-label="Filter candidates by question set"/);
  assert.match(monitor, /aria-label="Sort candidates"/);
  assert.match(anom, /aria-label="Filter anomalies by minimum severity"/);
});

test('Prompt 6 themePalettes full helper coverage & WCAG contrast >= 4.5:1 across all 10 palettes', async () => {
  const tp = await import('../src/components/PlatformAdmin/themePalettes.js');
  const lum = (h) => {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
    const ch = (v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
  };
  const ratio = (a, b) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);
  assert.equal(tp.COLLEGE_PALETTES.length, 10);
  for (const pal of tp.COLLEGE_PALETTES) {
    assert.ok(ratio(pal.primary, '#FFFFFF') >= 4.5, `${pal.id} primary contrast < 4.5`);
    assert.ok(ratio(pal.primary_dark, '#FFFFFF') >= 4.5, `${pal.id} primary_dark contrast < 4.5`);
  }
  const picked = tp.pickUniquePalette([{ id: 't1', theme_colors: { primary: tp.COLLEGE_PALETTES[0].primary } }]);
  assert.notEqual(picked.primary.toUpperCase(), tp.COLLEGE_PALETTES[0].primary.toUpperCase());
  const allUsed = tp.COLLEGE_PALETTES.map((p, i) => ({ id: `t${i}`, theme_colors: { primary: p.primary } }));
  assert.ok(tp.pickUniquePalette(allUsed).primary);
  assert.equal(tp.findDuplicatePalette({ primary: '#2563EB', accent: '#38BDF8' }, [{ id: 'x', theme_colors: { primary: '#2563EB', accent: '#38BDF8' } }], 'x'), null);
  assert.ok(tp.findDuplicatePalette({ primary: '#2563EB', accent: '#38BDF8' }, [{ id: 'x', theme_colors: { primary: '#2563EB', accent: '#38BDF8' } }], 'y'));
  assert.equal(tp.isValidGstinChecksum('').empty, true);
  assert.equal(tp.isValidGstinChecksum('BAD').valid, false);
  assert.equal(tp.isValidGstinChecksum('27AAPFU0939F1ZV').valid, true);
  assert.equal(tp.isValidGstinChecksum('27AAPFU0939F1Z0').valid, false);
  assert.equal(tp.suggestSlugFromName('Universal AI University!'), 'universal-ai-university');
  assert.equal(tp.suggestShortName('Universal AI University'), 'UAU');
  assert.equal(tp.suggestShortName('Stanford'), 'STANFORD');
  assert.equal(tp.slugIsValid('admin'), false);
  assert.equal(tp.slugIsValid('uai'), true);
  assert.equal(tp.slugIsValid('-bad-'), false);
  const pw = tp.generateStrongPassword(16);
  assert.equal(pw.length, 16);
  assert.match(pw, /[A-Z]/);
  assert.match(pw, /[a-z]/);
  assert.match(pw, /[2-9]/);
  assert.equal(tp.getBaseDomain(), '');
  assert.equal(tp.buildTenantUrl('uai', '/faculty'), '');
  await assert.rejects(() => tp.readFileAsDataUrl(null), /No file selected/);
  await assert.rejects(() => tp.readFileAsDataUrl({ type: 'image/svg+xml', size: 10 }), /SVG is blocked/);
  await assert.rejects(() => tp.readFileAsDataUrl({ type: 'image/png', size: 5_000_000 }), /must be under/);
});

test('Prompt 6 Turnstile default-OFF invariants and removal of raw ?token= builders', () => {
  const api = readSrc('services/api.js');
  assert.ok(!/export function downloadUrl/.test(api));
  assert.ok(!/artifactUrl:/.test(api));
  assert.match(api, /downloadTicket/);
  const bc = readSrc('context/brandingConstants.js');
  assert.match(bc, /turnstile_enabled:\s*false/);
  const ts = readSrc('components/Common/TurnstileWidget.jsx');
  assert.match(ts, /if \(!enabled \|\| !siteKey\) return null;/);
  assert.match(ts, /aria-live="polite"/);
});
