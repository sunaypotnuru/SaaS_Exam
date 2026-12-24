import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:18080';
const TENANT_HOST = __ENV.TENANT_HOST || 'load1.127.0.0.1.sslip.io';
const LAB_ID = __ENV.LAB_ID || 'LOAD-LAB-01';
const ENTRY_PW = __ENV.ENTRY_PW || 'LoadEntry#2026';
const STUDENT_PW = __ENV.STUDENT_PW || 'LoadStudent#2026';
const STUDENT_COUNT = Number(__ENV.STUDENT_COUNT || 100);
const STUDENT_OFFSET = Number(__ENV.STUDENT_OFFSET || 0);
const HOLD_SECONDS = Number(__ENV.HOLD_SECONDS || 30);
const REQ_TIMEOUT = __ENV.REQ_TIMEOUT || '90s';

const errRate = new Rate('exam_error_rate');
const loginTrend = new Trend('exam_login_ms');
const startTrend = new Trend('exam_start_ms');
const saveTrend = new Trend('exam_save_ms');
const stateTrend = new Trend('exam_state_ms');
const telTrend = new Trend('exam_telemetry_ms');

const st200 = new Counter('http_status_200');
const st401 = new Counter('http_status_401');
const st403 = new Counter('http_status_403');
const st409 = new Counter('http_status_409');
const st429 = new Counter('http_status_429');
const st5xx = new Counter('http_status_5xx');
const stTimeout = new Counter('http_status_timeout');
const stOther = new Counter('http_status_other');

function trackStatus(res) {
  const s = res.status;
  if (s === 200) st200.add(1);
  else if (s === 0) stTimeout.add(1);
  else if (s === 401) st401.add(1);
  else if (s === 403) st403.add(1);
  else if (s === 409) st409.add(1);
  else if (s === 429) st429.add(1);
  else if (s >= 500) st5xx.add(1);
  else stOther.add(1);
}

export const options = {
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
  scenarios: {
    exam_cohort: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { duration: '15s', target: STUDENT_COUNT },
        { duration: `${HOLD_SECONDS}s`, target: STUDENT_COUNT },
        { duration: '10s', target: 0 },
      ],
      gracefulRampDown: '15s',
    },
  },
  thresholds: {
    exam_error_rate: ['rate<0.05'],
  },
};

function hdrs(token) {
  const h = {
    Host: TENANT_HOST,
    'Content-Type': 'application/json',
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 ExamProctor/1.0.20',
  };
  if (token) h.Authorization = `Bearer ${token}`;
  return h;
}

export default function () {
  const idx = STUDENT_OFFSET + ((__VU - 1) % STUDENT_COUNT) + 1;
  const roll = `LOAD${String(idx).padStart(4, '0')}`;
  const fp = `k6fp${idx}`;

  const loginRes = http.post(
    `${BASE_URL}/api/student/login`,
    JSON.stringify({
      exam_lab_id: LAB_ID,
      entry_password: ENTRY_PW,
      roll_number: roll,
      password: STUDENT_PW,
      fingerprint: fp,
    }),
    { headers: hdrs(''), timeout: REQ_TIMEOUT }
  );
  loginTrend.add(loginRes.timings.duration);
  trackStatus(loginRes);
  const loginOk = check(loginRes, { 'login 200': (r) => r.status === 200 });
  errRate.add(!loginOk);
  if (!loginOk) {
    sleep(1);
    return;
  }

  let token = '';
  try {
    token = JSON.parse(loginRes.body).token || '';
  } catch (_) {
    errRate.add(true);
    stOther.add(1);
    return;
  }

  const startRes = http.post(
    `${BASE_URL}/api/student/start`,
    JSON.stringify({ vm_hint: '' }),
    { headers: hdrs(token), timeout: REQ_TIMEOUT }
  );
  startTrend.add(startRes.timings.duration);
  trackStatus(startRes);
  if (startRes.status !== 200) {
    errRate.add(true);
    return;
  }
  errRate.add(false);

  for (let i = 0; i < 3; i++) {
    const stRes = http.get(`${BASE_URL}/api/student/state`, { headers: hdrs(token), timeout: REQ_TIMEOUT });
    stateTrend.add(stRes.timings.duration);
    trackStatus(stRes);
    errRate.add(stRes.status !== 200);

    const saveRes = http.put(
      `${BASE_URL}/api/student/files`,
      JSON.stringify({
        files: [{ file_path: 'solution.py', file_content: `print(${idx * 10 + i})\n`, is_directory: false }],
        keystrokes: 20 + i * 10,
      }),
      { headers: hdrs(token), timeout: REQ_TIMEOUT }
    );
    saveTrend.add(saveRes.timings.duration);
    trackStatus(saveRes);
    errRate.add(saveRes.status !== 200);

    if (i === 1) {
      const telRes = http.post(
        `${BASE_URL}/api/student/telemetry`,
        JSON.stringify({ event_type: 'TAB_SWITCH_RETURN', details: { source: 'k6' } }),
        { headers: hdrs(token), timeout: REQ_TIMEOUT }
      );
      telTrend.add(telRes.timings.duration);
      trackStatus(telRes);
      errRate.add(telRes.status !== 200);
    }
    sleep(1);
  }
}
