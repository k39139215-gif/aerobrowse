// Private, single-mount DOM facade. Only the Rust caller holds the step function.
(id => {
    let write, request, resolveFetch, failed = false, fetched = false;
    let now = 0, scheduled = 0;
    const timers = [];
    const unsupported = () => {
        failed = true;
        throw new Error('Unsupported operation');
    };
    const mount = Object.freeze({
        get innerHTML() { return unsupported(); },
        get textContent() { return unsupported(); },
        set innerHTML(value) { write = ['html', value === null ? '' : String(value)]; },
        set textContent(value) { write = ['text', value == null ? '' : String(value)]; },
    });
    globalThis.window = globalThis;
    globalThis.document = Object.freeze({
        getElementById: key => key === id ? mount : unsupported(),
        querySelector: key => key === '#' + id ? mount : unsupported(),
        body: Object.freeze({dataset: Object.create(null)}),
    });
    // Virtual deadlines preserve callback order without sleeping or allowing
    // timers to extend the host's wall-clock budget.
    globalThis.setTimeout = (callback, delay = 0, ...args) => {
        if (typeof callback !== 'function' || !Number.isFinite(delay) ||
            ++scheduled > 16 || now + delay > 1000) return unsupported();
        timers.push({callback, args, due: now + Math.max(0, delay), key: scheduled});
        return scheduled;
    };
    globalThis.clearTimeout = key => {
        const index = timers.findIndex(t => t.key === key);
        if (index >= 0) timers.splice(index, 1);
    };
    globalThis.fetch = (path, options) => {
        if (fetched || typeof path !== 'string' || options !== undefined) return unsupported();
        fetched = true;
        request = path;
        return new Promise(resolve => { resolveFetch = resolve; });
    };
    return body => {
        if (failed) return unsupported();
        if (body !== undefined) {
            resolveFetch(Object.freeze({ok: true, status: 200,
                text: async () => body, json: async () => JSON.parse(body)}));
        } else if (request !== undefined) {
            const path = request;
            request = undefined;
            return ['fetch', path];
        } else if (timers.length) {
            timers.sort((a, b) => a.due - b.due || a.key - b.key);
            const {callback, args, due} = timers.shift();
            now = due;
            callback(...args);
        } else {
            return write || unsupported();
        }
        return ['again', ''];
    };
})
