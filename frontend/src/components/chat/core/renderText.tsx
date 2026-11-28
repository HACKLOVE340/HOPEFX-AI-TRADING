/**
 * The markdown subset the chat renders (**bold**, `code`, line breaks) without
 * a markdown dependency. Moved from AIChat.tsx; the code background is now the
 * --chat-code-bg token instead of a literal.
 */
import React from 'react';

export function renderText(text: string): React.ReactNode {
  const lines = text.split('\n');
  return lines.map((line, i) => {
    const parts: React.ReactNode[] = [];
    const regex = /(\*\*[^*]+\*\*|`[^`]+`)/g;
    let last = 0;
    let m: RegExpExecArray | null;
    let k = 0;
    while ((m = regex.exec(line)) !== null) {
      if (m.index > last) parts.push(line.slice(last, m.index));
      const tok = m[0];
      if (tok.startsWith('**')) parts.push(<strong key={`b${i}-${k}`}>{tok.slice(2, -2)}</strong>);
      else parts.push(<code key={`c${i}-${k}`} style={{ background: 'var(--chat-code-bg)', borderRadius: 4, padding: '0 4px', fontSize: '0.92em' }}>{tok.slice(1, -1)}</code>);
      last = m.index + tok.length;
      k++;
    }
    if (last < line.length) parts.push(line.slice(last));
    return (
      <React.Fragment key={i}>
        {parts.length ? parts : line}
        {i < lines.length - 1 && <br />}
      </React.Fragment>
    );
  });
}
