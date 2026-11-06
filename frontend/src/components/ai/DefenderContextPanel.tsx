import React from 'react';
import { BookOpen, ExternalLink, Shield } from 'lucide-react';

const REFERENCES = [
  { title: 'MITRE ATT&CK', detail: 'Map observed behavior to defensive tactics and techniques; never treat a technique as permission to execute it.', href: '/security' },
  { title: 'NIST CSF 2.0', detail: 'Govern, Identify, Protect, Detect, Respond, and Recover as a review vocabulary for posture and incident evidence.', href: '/transparency' },
  { title: 'OWASP defensive guidance', detail: 'Use application-security controls, logging, access boundaries, and secure design as prevention and review context.', href: '/docs' },
  { title: 'Diamond Model', detail: 'Correlate adversary, capability, infrastructure, and victim evidence without generating payloads or targeting systems.', href: '/audit' },
];

export const DefenderContextPanel: React.FC = () => <div style={{ display: 'grid', gap: 'var(--space-10)' }}>
  <div style={{ display: 'flex', gap: 'var(--space-9)', alignItems: 'center' }}><Shield size={17} color="var(--accent)" aria-hidden /><strong style={{ color: 'var(--text-strong)' }}>Defensive reference library</strong></div>
  <p style={{ margin: 0, color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Grounding for triage, review, and human approval. These references describe defensive context; they are not operational instructions.</p>
  <div style={{ display: 'grid', gap: 'var(--space-8)', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))' }}>{REFERENCES.map((reference) => <a key={reference.title} href={reference.href} style={{ display: 'block', padding: 'var(--space-12)', border: '1px solid var(--border)', borderRadius: 8, textDecoration: 'none' }}><div style={{ display: 'flex', gap: 'var(--space-7)', alignItems: 'center', color: 'var(--accent)', fontWeight: 800 }}><BookOpen size={15} aria-hidden />{reference.title}<ExternalLink size={12} aria-hidden /></div><div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', lineHeight: 1.5, marginTop: 'var(--space-7)' }}>{reference.detail}</div></a>)}</div>
</div>;

export default DefenderContextPanel;
