import React, { useState } from 'react';
import {
  Activity,
  AlertCircle,
  Building2,
  ChevronDown,
  ChevronRight,
  Clock,
  Code2,
  Database,
  HardDrive,
  RefreshCw,
  Server,
  ShieldCheck,
  Zap,
} from 'lucide-react';
import { fmtCleanCount, fmtEpochIst, fmtUptime } from './platformUtils';

function DiagCard({ icon: Icon, label, value, hint, tone = 'slate' }) {
  const palette = {
    green: { bg: '#dcfce7', color: '#166534', border: '#bbf7d0' },
    amber: { bg: '#fef3c7', color: '#92400e', border: '#fde68a' },
    red: { bg: '#fee2e2', color: '#991b1b', border: '#fecaca' },
    blue: { bg: '#dbeafe', color: '#1e40af', border: '#bfdbfe' },
    slate: { bg: '#f1f5f9', color: '#334155', border: '#e2e8f0' },
  }[tone] || { bg: '#f1f5f9', color: '#334155', border: '#e2e8f0' };

  return (
    <div
      style={{
        background: '#ffffff',
        border: `1px solid ${palette.border}`,
        borderRadius: 12,
        padding: '13px 15px',
        display: 'grid',
        gap: 6,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <span style={{ fontSize: '.74rem', fontWeight: 700, color: '#475569', textTransform: 'uppercase', letterSpacing: '.04em' }}>
          {label}
        </span>
        <span
          style={{
            width: 28,
            height: 28,
            borderRadius: 8,
            background: palette.bg,
            color: palette.color,
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <Icon size={15} />
        </span>
      </div>
      <div style={{ fontSize: '1.05rem', fontWeight: 800, color: palette.color, lineHeight: 1.25 }}>
        {value}
      </div>
      {hint && <div style={{ fontSize: '.75rem', color: '#64748b' }}>{hint}</div>}
    </div>
  );
}

export default function HealthDiagnosticsPage({ metrics, health, onRefresh, onOpenSettings }) {
  const [showRaw, setShowRaw] = useState(false);

  const overallOk = health?.status === 'ok';
  const dbOk = Boolean(health?.database_ok);
  const diskOk = Boolean(health?.data_dir_writable);
  const monitorOk = health?.monitor === 'healthy';
  const redisInfo = health?.redis || {};
  const redisTone = redisInfo.connected ? 'green' : (redisInfo.configured ? 'red' : 'amber');
  const redisLabel = redisInfo.connected ? 'Connected' : (redisInfo.configured ? 'Unavailable' : 'Not Configured');
  const langs = Array.isArray(health?.languages) ? health.languages : [];

  return (
    <>
      <div className="f-page-head">
        <div>
          <h1>Health &amp; Diagnostics</h1>
          <p>Live zero-PII platform metrics, service connectivity, background loop health, and installed sandbox languages.</p>
        </div>
        <div className="f-btn-row">
          <button type="button" className="f-btn" onClick={onRefresh}>
            <RefreshCw size={14} /> Refresh
          </button>
          {onOpenSettings && (
            <button type="button" className="f-btn" onClick={onOpenSettings}>
              Manage Admin Logins
            </button>
          )}
        </div>
      </div>

      {metrics && (
        <div className="f-stats">
          <div className="f-stat tone-blue">
            <div className="f-stat-icon"><Activity size={20} /></div>
            <div>
              <div className="f-stat-val">{fmtCleanCount(metrics.http?.requests_total)}</div>
              <div className="f-stat-label">HTTP Requests</div>
            </div>
          </div>
          <div className="f-stat tone-cyan">
            <div className="f-stat-icon"><Clock size={20} /></div>
            <div>
              <div className="f-stat-val">{Number(metrics.http?.latency_ms_avg ?? 0).toFixed(1)} ms</div>
              <div className="f-stat-label">Avg Latency</div>
              <div className="f-stat-hint">Max {Number(metrics.http?.latency_ms_max ?? 0).toFixed(1)} ms</div>
            </div>
          </div>
          <div className="f-stat tone-green">
            <div className="f-stat-icon"><ShieldCheck size={20} /></div>
            <div>
              <div className="f-stat-val">{fmtCleanCount(metrics.websockets?.total_ws)}</div>
              <div className="f-stat-label">Active WebSockets</div>
            </div>
          </div>
          <div className="f-stat tone-amber">
            <div className="f-stat-icon"><AlertCircle size={20} /></div>
            <div>
              <div className="f-stat-val">{fmtCleanCount(metrics.dropped_events)}</div>
              <div className="f-stat-label">Dropped Events</div>
            </div>
          </div>
        </div>
      )}

      <section className="f-card">
        <div className="f-card-head">
          <h3><Server size={16} /> System Diagnostics</h3>
          <span className={`ep-status-pill ${overallOk ? 'active' : 'suspended'}`}>
            {overallOk ? 'ALL HEALTHY' : 'DEGRADED'}
          </span>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(210px, 1fr))',
            gap: 12,
            marginBottom: 16,
          }}
        >
          <DiagCard
            icon={ShieldCheck}
            label="Overall Status"
            value={overallOk ? 'Healthy' : 'Degraded'}
            hint={`Uptime: ${fmtUptime(health?.uptime_seconds)}`}
            tone={overallOk ? 'green' : 'red'}
          />
          <DiagCard
            icon={Server}
            label="App Version"
            value={`v${health?.version || '—'}`}
            hint={`Migration ${health?.migration_version || '—'}`}
            tone="blue"
          />
          <DiagCard
            icon={Database}
            label="Database"
            value={`${String(health?.database || '—').toUpperCase()} · ${dbOk ? 'OK' : 'Error'}`}
            hint={dbOk ? 'Ping succeeded' : 'Database unreachable'}
            tone={dbOk ? 'green' : 'red'}
          />
          <DiagCard
            icon={HardDrive}
            label="Data Directory"
            value={diskOk ? 'Writable' : 'Read-Only / Missing'}
            hint={diskOk ? 'Snapshot & export storage OK' : 'Check container volume permissions'}
            tone={diskOk ? 'green' : 'red'}
          />
          <DiagCard
            icon={Zap}
            label="Valkey / Redis"
            value={redisLabel}
            hint={redisInfo.connected ? 'Multi-worker sync active' : 'In-memory fallback mode'}
            tone={redisTone}
          />
          <DiagCard
            icon={Clock}
            label="Monitor Loop"
            value={monitorOk ? 'Healthy' : 'Stale'}
            hint={fmtEpochIst(health?.monitor_last_tick)}
            tone={monitorOk ? 'green' : 'amber'}
          />
          <DiagCard
            icon={Building2}
            label="Tenants & Slots"
            value={`${fmtCleanCount(health?.tenants_count)} colleges`}
            hint={`${fmtCleanCount(health?.active_slots_count)} live launched ${Number(health?.active_slots_count || 0) === 1 ? 'slot' : 'slots'}`}
            tone="slate"
          />
          <DiagCard
            icon={Activity}
            label="Dropped Events"
            value={fmtCleanCount(health?.dropped_events)}
            hint={`${fmtCleanCount(health?.entitlement_modules_count)} entitlement modules`}
            tone={Number(health?.dropped_events || 0) > 0 ? 'amber' : 'green'}
          />
        </div>

        {langs.length > 0 && (
          <div style={{ marginBottom: 14 }}>
            <div className="f-section-title" style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 0 }}>
              <Code2 size={14} /> Installed Sandbox Languages ({langs.length})
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {langs.map((l) => {
                const label = typeof l === 'string' ? l : (l?.name || l?.id || '');
                const ok = typeof l === 'string' ? true : (l?.available !== false);
                return (
                  <span
                    key={label}
                    className="f-tag"
                    style={{
                      background: ok ? '#f0fdf4' : '#fef2f2',
                      color: ok ? '#166534' : '#991b1b',
                      borderColor: ok ? '#bbf7d0' : '#fecaca',
                    }}
                  >
                    {label}
                  </span>
                );
              })}
            </div>
          </div>
        )}

        <div style={{ borderTop: '1px solid #e2e8f0', paddingTop: 12 }}>
          <button
            type="button"
            className="f-btn sm"
            onClick={() => setShowRaw((v) => !v)}
            aria-expanded={showRaw}
          >
            {showRaw ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            {showRaw ? 'Hide Raw JSON' : 'View Raw JSON'}
          </button>
          {showRaw && (
            <pre
              className="mono"
              style={{
                background: '#0b1530',
                color: '#e2e8f0',
                padding: 14,
                borderRadius: 10,
                fontSize: '.78rem',
                overflowX: 'auto',
                marginTop: 10,
                maxHeight: 380,
              }}
            >
              {JSON.stringify(health, null, 2)}
            </pre>
          )}
        </div>
      </section>
    </>
  );
}
