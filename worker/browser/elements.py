"""Turn a page into a short, numbered list of things a user can interact with.

The LLM picks an element by its number; it never writes CSS selectors. Each
element gets a `data-ghostqa-id` attribute so the browser can find it again
reliably, even if two buttons have the same text.
"""

from __future__ import annotations

from pydantic import BaseModel

ID_ATTR = "data-ghostqa-id"
MAX_ELEMENTS = 80

# Runs in the page. Returns visible interactive elements in document order,
# in-viewport ones first when there are more than `max`.
_EXTRACT_JS = r"""
({attr, max}) => {
  document.querySelectorAll(`[${attr}]`).forEach(el => el.removeAttribute(attr));

  const SELECTOR = [
    'a[href]', 'button', 'input:not([type=hidden])', 'select', 'textarea', 'summary',
    '[role=button]', '[role=link]', '[role=tab]', '[role=menuitem]', '[role=checkbox]',
    '[role=switch]', '[role=option]', '[contenteditable=true]', '[onclick]',
  ].join(',');

  const visible = el => {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) > 0.05;
  };
  const clean = t => (t || '').replace(/\s+/g, ' ').trim();
  const labelFor = el => {
    if (el.getAttribute('aria-label')) return el.getAttribute('aria-label');
    if (el.id) {
      const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (l) return l.innerText;
    }
    const wrap = el.closest('label');
    if (wrap) return wrap.innerText;
    return '';
  };
  const nameOf = el => {
    const tag = el.tagName.toLowerCase();
    if (['input', 'select', 'textarea'].includes(tag)) {
      return clean(labelFor(el) || el.getAttribute('placeholder') || el.getAttribute('title') || el.name);
    }
    const img = el.querySelector('img[alt]');
    return clean(el.getAttribute('aria-label') || el.innerText || img?.alt || el.getAttribute('title') || el.value);
  };
  const roleOf = el => {
    const explicit = el.getAttribute('role');
    if (explicit) return explicit;
    const tag = el.tagName.toLowerCase();
    if (tag === 'a') return 'link';
    if (tag === 'select') return 'combobox';
    if (tag === 'textarea') return 'textbox';
    if (tag === 'input') {
      const t = (el.type || 'text').toLowerCase();
      if (['button', 'submit', 'reset', 'image'].includes(t)) return 'button';
      if (t === 'checkbox' || t === 'radio') return t;
      return 'textbox';
    }
    return tag === 'summary' ? 'button' : tag;
  };

  const seen = new Set();
  const all = [...document.querySelectorAll(SELECTOR)].filter(el => {
    if (seen.has(el) || !visible(el)) return false;
    // skip elements nested inside another interactive element we already list (e.g. a span in a button)
    for (const p of seen) if (p.contains(el) && p !== el && p.tagName === 'A') return false;
    seen.add(el);
    return true;
  });

  const vh = window.innerHeight;
  const inView = el => { const r = el.getBoundingClientRect(); return r.bottom > 0 && r.top < vh; };
  let chosen = all;
  if (all.length > max) {
    const a = all.filter(inView), b = all.filter(el => !inView(el));
    chosen = a.concat(b).slice(0, max);
    chosen.sort((x, y) => all.indexOf(x) - all.indexOf(y));
  }

  return chosen.map((el, i) => {
    const id = i + 1;
    el.setAttribute(attr, String(id));
    const tag = el.tagName.toLowerCase();
    const type = tag === 'input' ? (el.type || 'text').toLowerCase() : null;
    let value = null;
    if (['input', 'textarea', 'select'].includes(tag) && !['checkbox', 'radio', 'submit', 'button'].includes(type)) {
      value = type === 'password' ? (el.value ? '•'.repeat(Math.min(el.value.length, 8)) : '') : el.value;
    }
    let href = null;
    if (tag === 'a') {
      try {
        const u = new URL(el.href, location.href);
        href = u.origin === location.origin ? u.pathname + u.search + u.hash : u.href;
      } catch { href = el.getAttribute('href'); }
    }
    return {
      id, tag, role: roleOf(el), name: nameOf(el).slice(0, 80), type, value,
      href, disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true',
      checked: (type === 'checkbox' || type === 'radio') ? el.checked : null,
      required: !!el.required, in_viewport: inView(el),
      options: tag === 'select' ? [...el.options].slice(0, 10).map(o => clean(o.text)) : null,
    };
  });
}
"""

# Short text summary of the page: title, headings, and status/alert messages
# (where forms report success or errors).
_SUMMARY_JS = r"""
() => {
  const clean = t => (t || '').replace(/\s+/g, ' ').trim();
  const headings = [...document.querySelectorAll('h1, h2')].map(h => clean(h.innerText)).filter(Boolean).slice(0, 8);
  const messages = [...document.querySelectorAll('[role=alert], [role=status], .error, .toast')]
    .map(m => clean(m.innerText)).filter(Boolean).slice(0, 5);
  const text = clean(document.body ? document.body.innerText : '').slice(0, 600);
  return {title: document.title, headings, messages, text};
}
"""


class Element(BaseModel):
    id: int
    tag: str
    role: str
    name: str
    type: str | None = None
    value: str | None = None
    href: str | None = None
    disabled: bool = False
    checked: bool | None = None
    required: bool = False
    in_viewport: bool = True
    options: list[str] | None = None

    def describe(self, compact: bool = False) -> str:
        """One line for the prompt, e.g. `[7] textbox "Email" (email, required) value="a@b.c"`."""
        bits = [f"[{self.id}] {self.role}"]
        name = self.name[:40] if compact else self.name
        bits.append(f'"{name}"' if name else "(no label)")
        extra = [self.type] if self.role == "textbox" and self.type else []
        if self.required:
            extra.append("required")
        if self.disabled:
            extra.append("disabled")
        if self.checked is not None:
            extra.append("checked" if self.checked else "unchecked")
        if not self.in_viewport and not compact:
            extra.append("below fold")
        if extra:
            bits.append(f"({', '.join(extra)})")
        if self.href:
            bits.append(f"-> {self.href}")
        if self.value:
            bits.append(f'value="{self.value[:40]}"')
        if self.options:
            bits.append(f"options={self.options}")
        return " ".join(bits)


class PageSummary(BaseModel):
    title: str = ""
    headings: list[str] = []
    messages: list[str] = []
    text: str = ""


def extract_elements(page, max_elements: int = MAX_ELEMENTS) -> list[Element]:
    raw = page.evaluate(_EXTRACT_JS, {"attr": ID_ATTR, "max": max_elements})
    return [Element(**e) for e in raw]


def summarize_page(page) -> PageSummary:
    return PageSummary(**page.evaluate(_SUMMARY_JS))


def selector_for(element_id: int) -> str:
    return f'[{ID_ATTR}="{element_id}"]'
