import http from 'k6/http';
import ws from 'k6/ws';
import { check, sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'http://ep_mc_app:8000';
const WS_URL = __ENV.WS_URL || 'ws://ep_mc_app:8000';
const BASE_DOMAIN = __ENV.BASE_DOMAIN || '127.0.0.1.sslip.io';
const LAB_ID = __ENV.LAB_ID || 'MIDTERM-LAB-1';
const ENTRY_PW = __ENV.ENTRY_PW || 'McEntry#2026';
const STUDENT_PW = __ENV.STUDENT_PW || 'McStu#2026';
const WAVE_MODE = __ENV.WAVE_MODE || 'balanced';
const HOLD_SECONDS = Number(__ENV.HOLD_SECONDS || 30);
const REQ_TIMEOUT = __ENV.REQ_TIMEOUT || '45s';
const SLUGS = ['univ1', 'univ2', 'univ3', 'univ4', 'univ5'];

const errRate = new Rate('exam_error_rate');
const loginMs = new Trend('exam_login_ms');
const saveMs = new Trend('exam_save_ms');
const stateMs = new Trend('exam_state_ms');
const wsConnectOk = new Rate('ws_connect_ok_rate');
const wsDisconnects = new Counter('ws_disconnects');
const wsCrossLeak = new Counter('ws_cross_tenant_leaks');
const wsMsgCount = new Counter('ws_messages_received');

const st200 = new Counter('http_status_200');
const st401 = new Counter('http_status_401');
const st403 = new Counter('http_status_403');
const st404 = new Counter('http_status_404');
const st409 = new Counter('http_status_409');
const st429 = new Counter('http_status_429');
const st5xx = new Counter('http_status_5xx');
const stTimeout = new Counter('http_status_timeout');
const stOther = new Counter('http_status_other');

const colReq = {
  univ1: new Counter('reqs_univ1'),
  univ2: new Counter('reqs_univ2'),
  univ3: new Counter('reqs_univ3'),
  univ4: new Counter('reqs_univ4'),
  univ5: new Counter('reqs_univ5'),
};
const col429 = {
  univ1: new Counter('s429_univ1'),
  univ2: new Counter('s429_univ2'),
  univ3: new Counter('s429_univ3'),
  univ4: new Counter('s429_univ4'),
  univ5: new Counter('s429_univ5'),
};
const colSave = {
  univ1: new Trend('save_ms_univ1'),
  univ2: new Trend('save_ms_univ2'),
  univ3: new Trend('save_ms_univ3'),
  univ4: new Trend('save_ms_univ4'),
  univ5: new Trend('save_ms_univ5'),
};
const colState = {
  univ1: new Trend('state_ms_univ1'),
  univ2: new Trend('state_ms_univ2'),
  univ3: new Trend('state_ms_univ3'),
  univ4: new Trend('state_ms_univ4'),
  univ5: new Trend('state_ms_univ5'),
};
const colErr = {
  univ1: new Rate('err_univ1'),
  univ2: new Rate('err_univ2'),
  univ3: new Rate('err_univ3'),
  univ4: new Rate('err_univ4'),
  univ5: new Rate('err_univ5'),
};

function track(slug, res) {
  const s = res.status;
  colReq[slug].add(1);
  if (s === 200) st200.add(1);
  else if (s === 0) stTimeout.add(1);
  else if (s === 401) st401.add(1);
  else if (s === 403) st403.add(1);
  else if (s === 404) st404.add(1);
  else if (s === 409) st409.add(1);
  else if (s === 429) { st429.add(1); col429[slug].add(1); }
  else if (s >= 500) st5xx.add(1);
  else stOther.add(1);
}

function hdrs(host, token) {
  const h = {
    Host: host,
    'Content-Type': 'application/json',
    'User-Agent': 'Mozilla/5.0 Chrome/131.0.0.0 ExamProctor/1.0.20',
  };
  if (token) h.Authorization = `Bearer ${token}`;
  return h;
}

export const options = WAVE_MODE === 'noisy'
  ? {
      summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
      scenarios: {
        noisy_univ2: {
          executor: 'ramping-vus',
          exec: 'noisyUniv2',
          startVUs: 0,
          stages: [
            { duration: '10s', target: 300 },
            { duration: `${HOLD_SECONDS}s`, target: 300 },
            { duration: '10s', target: 0 },
          ],
          gracefulRampDown: '10s',
        },
        calm_others: {
          executor: 'ramping-vus',
          exec: 'calmOthers',
          startVUs: 0,
          stages: [
            { duration: '10s', target: 100 },
            { duration: `${HOLD_SECONDS}s`, target: 100 },
            { duration: '10s', target: 0 },
          ],
          gracefulRampDown: '10s',
        },
      },
    }
  : {
      summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
      scenarios: {
        balanced_5col: {
          executor: 'ramping-vus',
          exec: 'balancedFlow',
          startVUs: 0,
          stages: [
            { duration: '15s', target: Number(__ENV.TOTAL_VUS || 500) },
            { duration: `${HOLD_SECONDS}s`, target: Number(__ENV.TOTAL_VUS || 500) },
            { duration: '10s', target: 0 },
          ],
          gracefulRampDown: '15s',
        },
      },
    };

function runStudentFlow(slug, rollIdx, openWs) {
  const host = `${slug}.${BASE_DOMAIN}`;
  const roll = `CS2026${String(rollIdx).padStart(3, '0')}`;
  const fp = `mc_${slug}_${rollIdx}`;
  const marker = `${slug.toUpperCase()}_DRAFT`;

  const loginRes = http.post(
    `${BASE_URL}/api/student/login`,
    JSON.stringify({ exam_lab_id: LAB_ID, entry_password: ENTRY_PW, roll_number: roll, password: STUDENT_PW, fingerprint: fp }),
    { headers: hdrs(host, ''), timeout: REQ_TIMEOUT }
  );
  loginMs.add(loginRes.timings.duration);
  track(slug, loginRes);
  const lok = loginRes.status === 200;
  errRate.add(!lok);
  colErr[slug].add(!lok);
  if (!lok) { sleep(0.5); return; }

  let token = '';
  try { token = JSON.parse(loginRes.body).token || ''; } catch (_) { errRate.add(true); colErr[slug].add(true); return; }

  const startRes = http.post(`${BASE_URL}/api/student/start`, JSON.stringify({ vm_hint: '' }), { headers: hdrs(host, token), timeout: REQ_TIMEOUT });
  track(slug, startRes);
  if (startRes.status !== 200) { errRate.add(true); colErr[slug].add(true); return; }

  if (openWs) {
    const res = ws.connect(`${WS_URL}/ws/student?token=${encodeURIComponent(token)}`, { headers: { Host: host, Origin: `http://${host}`, 'User-Agent': 'Mozilla/5.0 Chrome/131.0.0.0 ExamProctor/1.0.20' } }, function (socket) {
      wsConnectOk.add(true);
      socket.on('message', function (msg) {
        wsMsgCount.add(1);
        for (const other of SLUGS) {
          if (other !== slug && msg.includes(`${other.toUpperCase()}_ONLY_PING`)) {
            wsCrossLeak.add(1);
          }
        }
      });
      socket.on('error', function () { wsDisconnects.add(1); });
      socket.setTimeout(function () { socket.close(); }, 3000);
    });
    if (!check(res, { 'ws 101': (r) => r && r.status === 101 })) {
      wsConnectOk.add(false);
    }
  }

  const stRes = http.get(`${BASE_URL}/api/student/state`, { headers: hdrs(host, token), timeout: REQ_TIMEOUT });
  stateMs.add(stRes.timings.duration);
  colState[slug].add(stRes.timings.duration);
  track(slug, stRes);
  errRate.add(stRes.status !== 200);
  colErr[slug].add(stRes.status !== 200);

  const saveRes = http.put(
    `${BASE_URL}/api/student/files`,
    JSON.stringify({ files: [{ file_path: 'solution.py', file_content: `print('${marker}_${rollIdx}')\n`, is_directory: false }], keystrokes: 10 }),
    { headers: hdrs(host, token), timeout: REQ_TIMEOUT }
  );
  saveMs.add(saveRes.timings.duration);
  colSave[slug].add(saveRes.timings.duration);
  track(slug, saveRes);
  errRate.add(saveRes.status !== 200);
  colErr[slug].add(saveRes.status !== 200);

  const telRes = http.post(
    `${BASE_URL}/api/student/telemetry`,
    JSON.stringify({ event_type: 'TAB_SWITCH_RETURN', details: { tag: `${slug}_wave` } }),
    { headers: hdrs(host, token), timeout: REQ_TIMEOUT }
  );
  track(slug, telRes);
  sleep(1);
}

export function balancedFlow() {
  const sIdx = (__VU - 1) % 5;
  const slug = SLUGS[sIdx];
  const rIdx = ((Math.floor((__VU - 1) / 5)) % 100) + 1;
  runStudentFlow(slug, rIdx, __ITER === 0 && rIdx <= 20);
}

export function noisyUniv2() {
  const host = `univ2.${BASE_DOMAIN}`;
  const rIdx = ((__VU - 1) % 200) + 1;
  const roll = `CS2026${String(rIdx).padStart(3, '0')}`;
  const res = http.post(
    `${BASE_URL}/api/student/login`,
    JSON.stringify({ exam_lab_id: LAB_ID, entry_password: ENTRY_PW, roll_number: roll, password: 'WrongPassword#99', fingerprint: `noisy_${__VU}` }),
    { headers: hdrs(host, ''), timeout: '20s' }
  );
  track('univ2', res);
  colErr.univ2.add(res.status >= 500 || res.status === 0);
  errRate.add(res.status >= 500 || res.status === 0);
  sleep(0.1);
}

export function calmOthers() {
  const others = ['univ1', 'univ3', 'univ4', 'univ5'];
  const slug = others[(__VU - 1) % 4];
  const rIdx = (Math.floor((__VU - 1) / 4) % 25) + 1;
  runStudentFlow(slug, rIdx, __ITER === 0 && rIdx <= 5);
}
