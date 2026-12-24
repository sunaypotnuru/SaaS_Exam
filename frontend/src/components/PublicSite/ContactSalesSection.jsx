import React, { useState } from 'react';
import { ChevronDown, Clock, Mail, MapPin, Phone, Send } from 'lucide-react';
import { publicSiteApi } from '../../services/api';
import TurnstileWidget from '../Common/TurnstileWidget';

export default function ContactSalesSection({
  contact = {},
  faqs = [],
  turnstileEnabled = false,
  turnstileSiteKey = '',
}) {
  const [form, setForm] = useState({
    name: '',
    institution: '',
    email: '',
    phone: '',
    role: '',
    student_count: '',
    message: '',
    website: '',
  });
  const [tsToken, setTsToken] = useState('');
  const [tsReset, setTsReset] = useState(0);
  const [sending, setSending] = useState(false);
  const [notice, setNotice] = useState(null);
  const [openFaq, setOpenFaq] = useState(0);

  const submit = async (e) => {
    e.preventDefault();
    setNotice(null);
    if (turnstileEnabled && turnstileSiteKey && !tsToken) {
      setNotice({ ok: false, text: 'Please complete the human verification check before sending.' });
      return;
    }
    setSending(true);
    try {
      const r = await publicSiteApi.submitContact({ ...form, turnstile_token: tsToken });
      setNotice({ ok: true, text: r?.message || 'Thank you! Our team will reply shortly.' });
      setForm({ name: '', institution: '', email: '', phone: '', role: '', student_count: '', message: '', website: '' });
      setTsReset((x) => x + 1);
    } catch (ex) {
      setNotice({ ok: false, text: ex?.message || 'Could not send your message. Please try again.' });
      setTsReset((x) => x + 1);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="ps-contact-grid">
      <div style={{ display: 'grid', gap: 18 }}>
        <div>
          <h2 style={{ margin: '0 0 8px', fontSize: '1.6rem', color: '#0b1220' }}>{contact.heading || 'Talk to our team'}</h2>
          <p style={{ margin: 0, color: '#475569' }}>{contact.subheading}</p>
        </div>

        <div style={{ display: 'grid', gap: 10 }}>
          {contact.email && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: '0.92rem' }}>
              <span className="ps-icon-pill" style={{ marginBottom: 0, width: 36, height: 36 }}><Mail size={16} /></span>
              <a href={`mailto:${contact.email}`} style={{ color: '#1e3a8a', fontWeight: 700, textDecoration: 'none', minHeight: 28, display: 'inline-flex', alignItems: 'center' }}>{contact.email}</a>
            </div>
          )}
          {contact.phone && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: '0.92rem' }}>
              <span className="ps-icon-pill" style={{ marginBottom: 0, width: 36, height: 36 }}><Phone size={16} /></span>
              <span>{contact.phone}</span>
            </div>
          )}
          {contact.office_hours && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: '0.92rem', color: '#334155' }}>
              <span className="ps-icon-pill" style={{ marginBottom: 0, width: 36, height: 36 }}><Clock size={16} /></span>
              <span>{contact.office_hours}</span>
            </div>
          )}
          {contact.location && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: '0.92rem', color: '#334155' }}>
              <span className="ps-icon-pill" style={{ marginBottom: 0, width: 36, height: 36 }}><MapPin size={16} /></span>
              <span>{contact.location}</span>
            </div>
          )}
        </div>

        {faqs.length > 0 && (
          <div id="faq" style={{ display: 'grid', gap: 10, marginTop: 8 }}>
            <h3 style={{ margin: '0 0 2px', fontSize: '1.15rem' }}>Frequently Asked Questions</h3>
            {faqs.map((faq, idx) => {
              const isOpen = openFaq === idx;
              return (
                <div key={idx} className="ps-faq-item">
                  <button
                    type="button"
                    className="ps-faq-btn"
                    aria-expanded={isOpen}
                    onClick={() => setOpenFaq(isOpen ? -1 : idx)}
                  >
                    <span>{faq.question}</span>
                    <ChevronDown size={16} style={{ flexShrink: 0, transform: isOpen ? 'rotate(180deg)' : 'none', transition: 'transform 0.2s ease' }} />
                  </button>
                  {isOpen && <div className="ps-faq-ans">{faq.answer}</div>}
                </div>
              );
            })}
          </div>
        )}
      </div>

      <form className="ps-form-card" onSubmit={submit} style={{ display: 'grid', gap: 12 }}>
        <h3 style={{ margin: '0 0 2px', fontSize: '1.2rem' }}>Request a Live Walkthrough</h3>
        {contact.response_note && <p style={{ margin: '0 0 4px', fontSize: '0.86rem', color: '#475569' }}>{contact.response_note}</p>}

        {notice && (
          <div
            role="status"
            style={{
              padding: '10px 12px',
              borderRadius: 10,
              fontSize: '0.88rem',
              fontWeight: 600,
              background: notice.ok ? '#ecfdf5' : '#fef2f2',
              color: notice.ok ? '#065f46' : '#991b1b',
              border: `1px solid ${notice.ok ? '#a7f3d0' : '#fecaca'}`,
            }}
          >
            {notice.text}
          </div>
        )}

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: 12 }}>
          <label className="ps-field">
            <span>Your Name *</span>
            <input required maxLength={100} value={form.name} onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))} placeholder="Dr. Ananya Rao" />
          </label>
          <label className="ps-field">
            <span>College / University *</span>
            <input required maxLength={150} value={form.institution} onChange={(e) => setForm((p) => ({ ...p, institution: e.target.value }))} placeholder="Institution name" />
          </label>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: 12 }}>
          <label className="ps-field">
            <span>Work Email *</span>
            <input required type="email" maxLength={140} value={form.email} onChange={(e) => setForm((p) => ({ ...p, email: e.target.value }))} placeholder="name@college.edu" />
          </label>
          <label className="ps-field">
            <span>Phone (optional)</span>
            <input maxLength={40} value={form.phone} onChange={(e) => setForm((p) => ({ ...p, phone: e.target.value }))} placeholder="+91 ..." />
          </label>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: 12 }}>
          <label className="ps-field">
            <span>Your Role</span>
            <input maxLength={80} value={form.role} onChange={(e) => setForm((p) => ({ ...p, role: e.target.value }))} placeholder="Dean / HOD / Exam Controller" />
          </label>
          <label className="ps-field">
            <span>Estimated Students</span>
            <input maxLength={40} value={form.student_count} onChange={(e) => setForm((p) => ({ ...p, student_count: e.target.value }))} placeholder="e.g. 1,500 per semester" />
          </label>
        </div>

        <label className="ps-field">
          <span>How can we help? *</span>
          <textarea required rows={4} maxLength={2000} value={form.message} onChange={(e) => setForm((p) => ({ ...p, message: e.target.value }))} placeholder="Tell us about your labs, theory papers, or target rollout timeline." />
        </label>

        <div aria-hidden="true" style={{ position: 'absolute', left: -9999, width: 1, height: 1, overflow: 'hidden' }}>
          <label>
            Website
            <input tabIndex={-1} autoComplete="off" value={form.website} onChange={(e) => setForm((p) => ({ ...p, website: e.target.value }))} />
          </label>
        </div>

        <TurnstileWidget enabled={turnstileEnabled} siteKey={turnstileSiteKey} resetKey={tsReset} onToken={setTsToken} />

        <button type="submit" disabled={sending} className="ps-btn-primary" style={{ justifySelf: 'start' }}>
          <Send size={16} /> {sending ? 'Sending…' : 'Send Inquiry'}
        </button>
      </form>
    </div>
  );
}
