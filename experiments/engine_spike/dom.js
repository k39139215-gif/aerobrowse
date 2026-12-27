(function () {
  'use strict';
  const nodes = __initialNodes;
  const roots = new Map();
  const frameDocuments = new Map();
  const initialFrames = __initialFrames || {};
  const errors = [];
  const objects = new Map();
  const listeners = new Map();
  const missing = (api) => { if (errors.length < 5000) errors.push({api, kind: 'missing_property'}); };
  const host = (request) => {
    const value = __bridge(JSON.stringify(request));
    if (value.host_error) throw new Error(value.host_error);
    return value;
  };
  const proxy = (value, label) => new Proxy(value, {
    get(target, key, receiver) {
      if (!(key in target) && typeof key === 'string') missing(label + '.' + key);
      return Reflect.get(target, key, receiver);
    }
  });
  const make = (tag, text = '') => {
    if (nodes.length >= 100000) throw new Error('HTML node limit exceeded');
    return nodes.push({tag, text, attrs: {}, children: [], parent: null}) - 1;
  };
  const remove = (id) => {
    const parent = nodes[id].parent;
    if (parent !== null) nodes[parent].children = nodes[parent].children.filter(c => c !== id);
    nodes[id].parent = null;
  };
  const append = (parent, child, before = null) => {
    if (parent === child) throw new Error('HierarchyRequestError');
    if (nodes[child].tag === '#fragment') {
      for (const c of [...nodes[child].children]) append(parent, c, before);
      return;
    }
    let cursor = parent;
    while (cursor !== null) { if (cursor === child) throw new Error('HierarchyRequestError'); cursor = nodes[cursor].parent; }
    remove(child);
    const position = before === null ? -1 : nodes[parent].children.indexOf(before);
    if (position < 0) nodes[parent].children.push(child); else nodes[parent].children.splice(position, 0, child);
    nodes[child].parent = parent;
  };
  const text = (id) => nodes[id].tag === '#text' ? nodes[id].text : nodes[id].tag === '#comment' ? '' : nodes[id].children.map(text).join('');
  const descendantElements = (id, predicate = () => true) => {
    const found = [];
    const visit = (parent) => {
      for (const child of nodes[parent].children) {
        if (!nodes[child].tag.startsWith('#') && predicate(child)) found.push(wrap(child));
        visit(child);
      }
    };
    visit(id);
    return found;
  };
  const matches = (id, selector) => {
    if (nodes[id].tag.startsWith('#')) return false;
    const bracket = selector.indexOf('[');
    const stem = bracket < 0 ? selector : selector.slice(0, bracket);
    const attribute = bracket < 0 ? '' : selector.slice(bracket + 1, -1);
    const equal = attribute.indexOf('=');
    const attrName = equal < 0 ? attribute : attribute.slice(0, equal);
    let attrValue = equal < 0 ? undefined : attribute.slice(equal + 1);
    if (attrValue && [34, 39].includes(attrValue.charCodeAt(0))) attrValue = attrValue.slice(1, -1);
    let accepted = !stem || stem === '*' || stem === nodes[id].tag;
    if (stem[0] === '#') accepted = nodes[id].attrs.id === stem.slice(1);
    if (stem[0] === '.') accepted = (nodes[id].attrs.class || '').split(' ').includes(stem.slice(1));
    return accepted && (bracket < 0 || (attrName in nodes[id].attrs && (attrValue === undefined || String(nodes[id].attrs[attrName]) === attrValue)));
  };
  const query = (id, selector) => {
    const selectors = selector.split(',').map(part => part.trim()).filter(Boolean);
    if (selectors.length === 0 || selectors.some(part => /[ >+~]/.test(part))) { missing('selector ' + selector); throw new Error('Unsupported selector'); }
    const found = [];
    const visit = (parent) => { for (const child of nodes[parent].children) { if (selectors.some(part => matches(child, part))) found.push(wrap(child)); visit(child); } };
    visit(id); return found;
  };
  const graft = (source, id) => {
    const offset = nodes.length;
    if (offset + source.length > 100000) throw new Error('HTML node limit exceeded');
    for (const node of source) nodes.push({...node, parent: node.parent === null ? null : node.parent + offset, children: node.children.map(c => c + offset)});
    for (const child of [...nodes[offset].children]) append(id, child);
  };
  class Event {
    constructor(type, options = {}) { Object.assign(this, {type, bubbles: false, cancelable: false, defaultPrevented: false, target: null, currentTarget: null}, options); }
    preventDefault() { this.defaultPrevented = true; }
    stopPropagation() { this.stopped = true; }
  }
  const dispatch = (id, event) => {
    event.target ??= wrap(id); event.currentTarget = wrap(id);
    for (const listener of [...(listeners.get(id)?.get(event.type) || [])]) {
      if (typeof listener === 'function') listener.call(wrap(id), event); else listener.handleEvent(event);
    }
    const property = objects.get(id)?.['on' + event.type];
    if (typeof property === 'function') property.call(wrap(id), event);
    const source = nodes[id].attrs['on' + event.type];
    if (source) Function('event', source).call(wrap(id), event);
    if (event.bubbles && !event.stopped && nodes[id].parent !== null) dispatch(nodes[id].parent, event);
    return !event.defaultPrevented;
  };
  class Node {
    constructor(id) { this._id = id; this._style = {}; this._content = null; this._value = undefined; }
    get nodeType() { return nodes[this._id].tag === '#text' ? 3 : nodes[this._id].tag === '#comment' ? 8 : nodes[this._id].tag === '#document' ? 9 : nodes[this._id].tag === '#fragment' ? 11 : 1; }
    get nodeName() { return nodes[this._id].tag.toUpperCase(); }
    get tagName() { return this.nodeName; }
    get localName() { return nodes[this._id].tag; }
    get type() { return this.getAttribute('type') || ({input: 'text', button: 'submit'}[this.localName] || ''); }
    get namespaceURI() { return 'http://www.w3.org/1999/xhtml'; }
    get ownerDocument() { return this._treeRoot() === 0 ? document : (this._treeRoot() === this._id ? document : wrap(this._treeRoot())); }
    get parentNode() { const p = nodes[this._id].parent; return p === null ? null : wrap(p); }
    get parentElement() { return this.parentNode?.nodeType === 1 ? this.parentNode : null; }
    _treeRoot() { let cursor = this._id; while (nodes[cursor].parent !== null) cursor = nodes[cursor].parent; return cursor; }
    getRootNode(options = {}) { let cursor = this._id; while (nodes[cursor].parent !== null) cursor = nodes[cursor].parent; if (options.composed && roots.has(cursor)) return wrap(roots.get(cursor)); return wrap(cursor); }
    get childNodes() { return nodes[this._id].children.map(wrap); }
    get children() { return this.childNodes.filter(c => c.nodeType === 1); }
    get firstChild() { return this.childNodes[0] || null; }
    get lastChild() { return this.childNodes.at(-1) || null; }
    get nextSibling() { const a = this.parentNode?.childNodes || []; return a[a.findIndex(c => c._id === this._id) + 1] || null; }
    get previousSibling() { const a = this.parentNode?.childNodes || []; return a[a.findIndex(c => c._id === this._id) - 1] || null; }
    get textContent() { return text(this._id); }
    set textContent(value) {
      if (this.nodeType === 3 || this.nodeType === 8) { nodes[this._id].text = String(value ?? ''); return; }
      for (const child of [...nodes[this._id].children]) remove(child);
      if (value !== '' && value !== null) append(this._id, make('#text', String(value)));
    }
    get nodeValue() { return [3, 8].includes(this.nodeType) ? nodes[this._id].text : null; }
    set nodeValue(value) { nodes[this._id].text = String(value); }
    get data() { return this.nodeValue; }
    set data(value) { this.nodeValue = value; }
    get id() { return this.getAttribute('id') || ''; }
    set id(value) { this.setAttribute('id', value); }
    get className() { return this.getAttribute('class') || ''; }
    set className(value) { this.setAttribute('class', value); }
    get style() { return this._style; }
    get attributes() { return Object.entries(nodes[this._id].attrs).map(([name, value]) => ({name, value})); }
    get dataset() { return new Proxy({}, {get: (_, k) => this.getAttribute('data-' + k), set: (_, k, v) => { this.setAttribute('data-' + k, v); return true; }}); }
    get href() { return host({op: 'url', value: this.getAttribute('href') || '', base: location.href}).href; }
    set href(value) { this.setAttribute('href', value); }
    get value() { return this._value ?? this.getAttribute('value') ?? ''; }
    set value(value) { this._value = String(value); this.setAttribute('value', value); }
    get checked() { return this.hasAttribute('checked'); }
    set checked(v) { if (v) this.setAttribute('checked', ''); else this.removeAttribute('checked'); }
    get disabled() { return this.hasAttribute('disabled'); }
    set disabled(v) { if (v) this.setAttribute('disabled', ''); else this.removeAttribute('disabled'); }
    get options() { return this.localName === 'select' ? descendantElements(this._id, id => nodes[id].tag === 'option') : undefined; }
    get shadowRoot() { const root = roots.get(this._id); return root !== undefined && nodes[root].shadowMode === 'open' ? wrap(root) : null; }
    get selectedIndex() { return this.localName === 'select' ? this.options.findIndex(option => option.hasAttribute('selected')) : -1; }
    get innerHTML() { return host({op: 'serialize', nodes, id: this._id, children: true}); }
    set innerHTML(value) {
      for (const child of [...nodes[this._id].children]) remove(child);
      graft(host({op: 'parse', value: String(value)}), this._id);
    }
    get content() {
      if (this.localName !== 'template') return undefined;
      if (!this._content) { this._content = wrap(make('#fragment')); for (const c of [...nodes[this._id].children]) append(this._content._id, c); }
      return this._content;
    }
    appendChild(child) { append(this._id, child._id); return child; }
    insertBefore(child, before) { append(this._id, child._id, before?._id ?? null); return child; }
    removeChild(child) { if (nodes[child._id].parent !== this._id) throw new Error('NotFoundError'); remove(child._id); return child; }
    replaceChild(child, old) { this.insertBefore(child, old); this.removeChild(old); return old; }
    remove() { remove(this._id); }
    hasChildNodes() { return this.childNodes.length > 0; }
    contains(child) { let cursor = child; while (cursor) { if (cursor._id === this._id) return true; cursor = cursor.parentNode; } return false; }
    cloneNode(deep = false) {
      const fresh = wrap(make(nodes[this._id].tag, nodes[this._id].text));
      nodes[fresh._id].attrs = {...nodes[this._id].attrs};
      if (deep) for (const child of this.childNodes) fresh.appendChild(child.cloneNode(true));
      return fresh;
    }
    setAttribute(name, value) { nodes[this._id].attrs[name] = String(value); }
    getAttribute(name) { return Object.hasOwn(nodes[this._id].attrs, name) ? nodes[this._id].attrs[name] ?? '' : null; }
    hasAttribute(name) { return Object.hasOwn(nodes[this._id].attrs, name); }
    removeAttribute(name) { delete nodes[this._id].attrs[name]; }
    setAttributeNS(namespace, name, value) { this.setAttribute(name, value); }
    removeAttributeNS(namespace, name) { this.removeAttribute(name); }
    querySelector(selector) { return query(this._id, selector)[0] || null; }
    querySelectorAll(selector) { return query(this._id, selector); }
    matches(selector) { return matches(this._id, selector); }
    addEventListener(type, listener) { const map = listeners.get(this._id) || new Map(); listeners.set(this._id, map); const set = map.get(type) || new Set(); map.set(type, set); set.add(listener); }
    removeEventListener(type, listener) { listeners.get(this._id)?.get(type)?.delete(listener); }
    dispatchEvent(event) { return dispatch(this._id, event); }
    click() { return this.dispatchEvent(new Event('click', {bubbles: true})); }
    attachShadow(init) {
      if (!init || !['open', 'closed'].includes(init.mode)) throw new Error('NotSupportedError');
      if (roots.has(this._id)) throw new Error('NotSupportedError');
      const id = make('#shadow-root');
      nodes[id].parent = null; nodes[id].host = this._id; nodes[id].shadowMode = init.mode;
      roots.set(this._id, id);
      const root = wrap(id); root.mode = init.mode; root.host = wrap(this._id);
      root.innerHTML = '';
      return root;
    }
  }
  class ShadowRoot extends Node {}
  class Element extends Node {}
  class HTMLElement extends Element {}
  class SVGElement extends Element {}
  class HTMLIFrameElement extends HTMLElement {}
  const isSvgNode = (id) => {
    let cursor = id;
    while (cursor !== null) {
      if (nodes[cursor].tag === 'svg') return true;
      cursor = nodes[cursor].parent;
    }
    return false;
  };
  function wrap(id) {
    if (!objects.has(id)) {
      const tag = nodes[id].tag;
      const Constructor = tag === '#shadow-root' ? ShadowRoot : tag === '#document' || tag.startsWith('#') ? Node : tag === 'iframe' ? HTMLIFrameElement : isSvgNode(id) ? SVGElement : HTMLElement;
      objects.set(id, proxy(new Constructor(id), tag === '#document' ? 'document' : tag));
    }
    return objects.get(id);
  }
  const document = wrap(0);
  Object.assign(document, {
    createElement: tag => wrap(make(String(tag).toLowerCase())),
    createElementNS: (namespace, tag) => wrap(make(String(tag).toLowerCase())),
    createTextNode: value => wrap(make('#text', String(value))),
    createComment: value => wrap(make('#comment', String(value))),
    createDocumentFragment: () => wrap(make('#fragment')),
    getElementById: id => query(0, '#' + id)[0] || null,
    getElementsByTagName: tag => query(0, tag),
    readyState: 'loading',
  });
  for (const [key, selector] of [['body', 'body'], ['head', 'head'], ['documentElement', 'html']]) Object.defineProperty(document, key, {get: () => document.querySelector(selector)});
  Object.defineProperty(document, 'activeElement', {get: () => document.body});
  for (let id = 1; id < nodes.length; id++) {
    if (nodes[id].tag !== 'template' || !('shadowrootmode' in nodes[id].attrs || 'shadowroot' in nodes[id].attrs)) continue;
    const hostId = nodes[id].parent;
    if (hostId === null || roots.has(hostId)) continue;
    const mode = nodes[id].attrs.shadowrootmode || 'open';
    const rootId = make('#shadow-root');
    nodes[rootId].host = hostId; nodes[rootId].shadowMode = mode;
    roots.set(hostId, rootId);
    const templateChildren = [...nodes[id].children];
    for (const child of templateChildren) append(rootId, child);
    remove(id);
  }
  for (const [key, details] of Object.entries(initialFrames)) {
    const id = Number(key);
    if (!details || id < 0 || id >= nodes.length || nodes[id].tag !== 'iframe') continue;
    installFrame(id, details);
  }
  const location = host({op: 'url', value: __initialURL, base: __initialURL});
  const timers = new Map(); let nextTimer = 1;
  const setTimeout = (callback, delay = 0, ...args) => { const id = nextTimer++; timers.set(id, {callback, args, due: Date.now() + Math.max(0, Number(delay) || 0)}); return id; };
  const clearTimeout = id => timers.delete(id);
  const __tick = () => {
    let count = 0;
    for (const [id, timer] of [...timers]) {
      if (timer.due <= Date.now()) { timers.delete(id); if (typeof timer.callback === 'function') timer.callback(...timer.args); else (0, eval)(String(timer.callback)); count++; }
      if (count >= 1000) throw new Error('Timer task limit exceeded');
    }
    return {pending: timers.size, delay: timers.size ? Math.max(0, Math.min(...[...timers.values()].map(t => t.due)) - Date.now()) : 0};
  };
  class Response {
    constructor(body, options) { this.body = body; Object.assign(this, options); this.ok = this.status >= 200 && this.status < 300; }
    text() { return Promise.resolve(this.body); }
    json() { return this.text().then(JSON.parse); }
  }
  function installFrame(id, details) {
    if (!details || !details.accessible || typeof details.html !== 'string') {
      frameDocuments.set(id, null);
      wrap(id).dispatchEvent(new Event('load'));
      return;
    }
    const documentId = make('#document');
    const parsed = host({op: 'parse', value: details.html});
    graft(parsed, documentId);
    nodes[id].frame_document = documentId;
    const frameDocument = wrap(documentId);
    frameDocument.URL = details.url;
    frameDocument.readyState = 'complete';
    frameDocument.defaultView = {document: frameDocument, location: {href: details.url}};
    frameDocuments.set(id, frameDocument);
    wrap(id).dispatchEvent(new Event('load'));
  }
  const fetch = (url, options = {}) => {
    try { const response = host({op: 'fetch', value: String(url), base: location.href, method: options.method || 'GET', body: options.body || ''}); return Promise.resolve(new Response(response.body, response)); }
    catch (error) { return Promise.reject(error); }
  };
  const diagnostic = (kind, args) => {
    const error = args.find(value => value instanceof Error);
    errors.push({kind, message: args.map(String).join(' '), ...(error ? {stack: error.stack} : {})});
  };
  Object.defineProperty(HTMLIFrameElement.prototype, 'contentDocument', {get() { return frameDocuments.get(this._id) ?? null; }});
  Object.defineProperty(HTMLIFrameElement.prototype, 'contentWindow', {get() { const frameDocument = frameDocuments.get(this._id); return frameDocument ? frameDocument.defaultView : null; }});
  Object.assign(globalThis, {document, location, Node, Element, HTMLElement, SVGElement, HTMLIFrameElement, ShadowRoot, Event, CustomEvent: Event, performance: {now: () => host({op: 'monotonic'}), timeOrigin: Date.now()}, setTimeout, clearTimeout, queueMicrotask: callback => Promise.resolve().then(callback), fetch, Response, navigator: proxy({userAgent: 'AeroBrowse feasibility spike'}, 'navigator'), history: {pushState(state, title, url) { Object.assign(location, host({op: 'url', value: String(url), base: location.href})); }}, console: {log() {}, error(...args) { diagnostic('console_error', args); }, warn(...args) { diagnostic('console_warning', args); }}, __tick, __dump: () => nodes.map((node, id) => ({...node, shadow_root: roots.get(id) ?? null})), __installFrame: (id, details) => installFrame(id, details), __diagnostics: () => errors, __ready: () => { document.readyState = 'complete'; document.dispatchEvent(new Event('DOMContentLoaded')); for (const id of frameDocuments.keys()) wrap(id).dispatchEvent(new Event('load')); }, __clickLabel: label => { const target = [...objects.values()].find(n => n.nodeType === 1 && ['a', 'button'].includes(n.localName) && n.textContent.trim() === label) || document.querySelectorAll('a').find(n => n.textContent.trim() === label); if (!target) throw new Error('Missing action ' + label); target.click(); }});
  globalThis.window = proxy(globalThis, 'window');
  globalThis.self = window;
  document.defaultView = window;
})();
