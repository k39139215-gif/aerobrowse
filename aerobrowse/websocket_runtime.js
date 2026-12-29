((token) => {
  if (globalThis.__aeroSocketDispatch) return;
  const binding = globalThis.__aeroSocketBinding;
  const NativeSocket = globalThis.WebSocket;
  const addListener = EventTarget.prototype.addEventListener;
  const schedule = globalThis.setTimeout;
  const stringify = JSON.stringify;
  const create = Object.create;
  const entries = Object.entries;
  const urlHref = Object.getOwnPropertyDescriptor(URL.prototype, 'href').get;
  const nativeClose = NativeSocket.prototype.close;
  const apply = Reflect.apply;
  const violationDisposition = Object.getOwnPropertyDescriptor(SecurityPolicyViolationEvent.prototype, 'disposition').get;
  const violationDirective = Object.getOwnPropertyDescriptor(SecurityPolicyViolationEvent.prototype, 'effectiveDirective').get;
  const sockets = new Map();
  const policyChecks = new Set();
  const setAdd = Set.prototype.add;
  const setDelete = Set.prototype.delete;
  const setValues = Set.prototype.values;
  const setIteratorNext = Object.getPrototypeOf(apply(setValues, policyChecks, [])).next;
  const limit = 256 * 1024;
  let serial = 0;
  apply(addListener, globalThis, ['securitypolicyviolation', event => {
    if (event.isTrusted && apply(violationDisposition, event, []) === 'enforce' && apply(violationDirective, event, []) === 'connect-src') {
      const checks = apply(setValues, policyChecks, []);
      let next = apply(setIteratorNext, checks, []);
      while (!next.done) {
        next.value.blocked = true;
        next = apply(setIteratorNext, checks, []);
      }
    }
  }, true]);
  function emit(socket, type, extra = {}) {
    const message = create(null);
    message.id = socket._id;
    message.type = type;
    message.token = token;
    for (const [key, value] of entries(extra)) message[key] = value;
    binding(stringify(message));
  }
  function finish(socket, error) {
    if (socket.readyState === 3) return;
    socket.readyState = 3;
    sockets.delete(socket._id);
    if (error) socket.dispatchEvent(new Event('error'));
    socket.dispatchEvent(new CloseEvent('close', {code: 1001, reason: 'Connection closed', wasClean: false}));
  }
  class BrokerSocket extends EventTarget {
    constructor(url, protocols = []) {
      super();
      const target = new URL(url, document.baseURI);
      if (target.protocol === 'http:') target.protocol = 'ws:';
      if (target.protocol === 'https:') target.protocol = 'wss:';
      if (!['ws:', 'wss:'].includes(target.protocol) || target.hash || target.username || target.password) {
        throw new DOMException('Invalid WebSocket URL', 'SyntaxError');
      }
      const destination = apply(urlHref, target, []);
      const offered = typeof protocols === 'string' ? [protocols] : Array.from(protocols);
      if (offered.length > 16 || new Set(offered).size !== offered.length || offered.some(p => typeof p !== 'string' || !/^[!#$%&'*+\-.^_`|~0-9A-Za-z]{1,128}$/.test(p))) {
        throw new DOMException('Invalid WebSocket protocols', 'SyntaxError');
      }
      this._id = String(++serial);
      this.url = destination;
      this.protocol = '';
      this.extensions = '';
      this.readyState = 0;
      this.bufferedAmount = 0;
      this.binaryType = 'blob';
      this._pending = Promise.resolve();
      this._handlers = {};
      sockets.set(this._id, this);
      // Chromium checks the initiating document's CSP and mixed-content rules.
      // Its probe remains inside the network namespace and cannot reach the host.
      const check = {blocked: false};
      apply(setAdd, policyChecks, [check]);
      const probe = new NativeSocket(destination, offered);
      apply(addListener, probe, ['error', event => {
        if (!event.isTrusted) return;
        schedule(() => {
          apply(setDelete, policyChecks, [check]);
          if (check.blocked || this.readyState !== 0) {
            finish(this, true);
            return;
          }
          emit(this, 'connect', {url: destination, protocols: offered});
        }, 0);
      }]);
      apply(addListener, probe, ['open', event => {
        if (!event.isTrusted) return;
        apply(nativeClose, probe, []);
        apply(setDelete, policyChecks, [check]);
        finish(this, true);
      }]);
      // Cancelling after Chromium's synchronous policy check avoids failed-connect backoff.
      apply(nativeClose, probe, []);
    }
    send(value) {
      if (this.readyState === 0) throw new DOMException('WebSocket is connecting', 'InvalidStateError');
      if (this.readyState !== 1) return;
      const binary = value instanceof Blob || value instanceof ArrayBuffer || ArrayBuffer.isView(value);
      const size = value instanceof Blob ? value.size : value instanceof ArrayBuffer ? value.byteLength : ArrayBuffer.isView(value) ? value.byteLength : new TextEncoder().encode(String(value)).length;
      if (size > limit || this.bufferedAmount + size > limit * 4) {
        emit(this, 'close');
        finish(this, true);
        return;
      }
      this.bufferedAmount += size;
      this._pending = this._pending.then(async () => {
        if (this.readyState !== 1) return;
        let data = String(value);
        if (binary) {
          const bytes = value instanceof Blob ? new Uint8Array(await value.arrayBuffer()) : value instanceof ArrayBuffer ? new Uint8Array(value) : new Uint8Array(value.buffer, value.byteOffset, value.byteLength);
          let text = '';
          for (const byte of bytes) text += String.fromCharCode(byte);
          data = btoa(text);
        }
        emit(this, 'message', {data, binary});
        this.bufferedAmount -= size;
      }).catch(() => { emit(this, 'close'); finish(this, true); });
    }
    close(code, reason = '') {
      if (code !== undefined && code !== 1000 && (code < 3000 || code > 4999)) throw new DOMException('Invalid close code', 'InvalidAccessError');
      if (new TextEncoder().encode(reason).length > 123) throw new DOMException('Close reason too long', 'SyntaxError');
      if (this.readyState >= 2) return;
      this.readyState = 2;
      emit(this, 'close');
      finish(this, false);
    }
  }
  for (const [name, value] of Object.entries({CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3})) {
    Object.defineProperty(BrokerSocket, name, {value, enumerable: true});
    Object.defineProperty(BrokerSocket.prototype, name, {value, enumerable: true});
  }
  for (const type of ['open', 'message', 'error', 'close']) {
    Object.defineProperty(BrokerSocket.prototype, 'on' + type, {
      get() { return this._handlers[type] || null; },
      set(handler) {
        if (this._handlers[type]) this.removeEventListener(type, this._handlers[type]);
        this._handlers[type] = typeof handler === 'function' ? handler : null;
        if (this._handlers[type]) this.addEventListener(type, this._handlers[type]);
      }
    });
  }
  globalThis.__aeroSocketDispatch = event => {
    const socket = sockets.get(event.id);
    if (!socket) return true;
    if (event.type === 'open' && socket.readyState === 0) {
      socket.protocol = event.protocol;
      socket.readyState = 1;
      socket.dispatchEvent(new Event('open'));
    } else if (event.type === 'message' && socket.readyState === 1) {
      let data = event.data;
      if (event.binary) {
        const bytes = Uint8Array.from(atob(data), ch => ch.charCodeAt(0));
        data = socket.binaryType === 'arraybuffer' ? bytes.buffer : new Blob([bytes]);
      }
      socket.dispatchEvent(new MessageEvent('message', {data, origin: new URL(socket.url).origin}));
    } else if (event.type === 'closed') finish(socket, socket.readyState === 0);
    return true;
  };
  globalThis.WebSocket = BrokerSocket;
})("__AERO_SOCKET_TOKEN__");
