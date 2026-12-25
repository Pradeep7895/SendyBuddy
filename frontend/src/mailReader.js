import React from 'react';
import { parseFragment } from 'parse5';
import { secureUrl } from './security.js';

// Parse without a browser DOM. Only explicit React elements and text reach the page.
const safe = new Set('p div span br hr strong b i em u s pre code blockquote ul ol li h1 h2 h3 h4 h5 h6'.split(' '));
const drop = new Set('style script svg math iframe object embed form template noscript title head audio video canvas'.split(' '));
const attr = (node, name) => node.attrs?.find(item => item.name === name)?.value;

export function renderMail(html) {
  if (html.length > 500000) return 'Large message. Switch to plain text to read it.';
  let remaining = 12000;
  function render(node, index, depth) {
    if (--remaining < 0) return null;
    if (depth > 50) return ' [Nested content omitted] ';
    if (node.nodeName === '#text') return node.value;
    const tag = node.tagName;
    if (!tag || drop.has(tag)) return null;
    const children = (node.childNodes || []).map((child, i) => render(child, i, depth + 1));
    const key = index;
    if (tag === 'a' || tag === 'img') {
      const image = tag === 'img';
      const url = secureUrl(attr(node, image ? 'src' : 'href'));
      const label = image ? 'Image blocked' : children;
      if (!url) return React.createElement('span', { key }, label, image ? ' ' : ' [Link disabled]');
      const open = () => {
        const warning = image ? 'Opening this image can tell the sender you read the email.' :
          'The sender controls this link. Check the destination before continuing.';
        if (window.confirm(warning + '\n\nDomain: ' + url.hostname + '\n\n' + url.href)) {
          window.open(url.href, '_blank', 'noopener,noreferrer');
        }
      };
      return React.createElement('span', { key }, label, ' ',
        React.createElement('button', { type: 'button', className: 'mail-link', onClick: open, dir: 'ltr' },
          (image ? 'View image at ' : 'Visit ') + url.hostname));
    }
    return React.createElement(safe.has(tag) ? tag : 'div', { key },
      tag === 'br' || tag === 'hr' ? undefined : children);
  }
  const result = parseFragment(html).childNodes.map((node, i) => render(node, i, 0));
  return remaining < 0 ? 'Complex message. Switch to plain text to read it.' : result;
}
