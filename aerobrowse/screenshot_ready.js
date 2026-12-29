// Evaluated in an isolated world. A stalled webfont or throttled frame must
// not consume the entire capture deadline.
async function waitForScreenshot(viewport = false) {
    let timer, scriptTimer;
    const listeners = new AbortController();
    const deadline = new Promise(resolve => {
        timer = setTimeout(() => resolve(false), 2000);
    });
    const frame = () => new Promise(resolve => requestAnimationFrame(() => resolve(true)));
    const settle = promises => Promise.race([Promise.all(promises).then(() => true), deadline]);
    const loaded = element => new Promise(resolve => {
        const options = {once: true, signal: listeners.signal};
        element.addEventListener("load", resolve, options);
        element.addEventListener("error", resolve, options);
    });
    // Controls may be populated by a second script inserted during load.
    // Give async work a short grace period. Analytics or redirects should
    // never force a load fallback on their own.
    const seen = new Set();
    const pendingScripts = () => {
        const pending = [];
        for (const script of document.scripts) {
            if (!script.async || !script.src || seen.has(script)) continue;
            seen.add(script);
            if (performance.getEntriesByName(script.src, "resource").length) continue;
            pending.push(loaded(script));
        }
        return pending;
    };
    const paint = async () => {
        if (!await settle([document.fonts.ready])) return false;
        if (!await Promise.race([frame(), deadline])) return false;
        return Promise.race([frame(), deadline]);
    };
    try {
        if (!viewport) return await paint();
        let grace;
        let scripts = [];
        do {
            let expired = false;
            if (scripts.length) {
                grace ??= new Promise(resolve => {
                    scriptTimer = setTimeout(() => resolve(false), 600);
                });
                expired = !await Promise.race([settle(scripts), grace]);
            }
            const styles = [];
            for (const link of document.querySelectorAll('link[rel~="stylesheet" i][href]')) {
                if (link.disabled || link.sheet || (link.media && !matchMedia(link.media).matches)) continue;
                // A sheet that failed before this check has already fired its error event.
                if (document.readyState === "complete") continue;
                styles.push(loaded(link));
            }
            if (!await settle(styles)) return false;
            const images = [];
            for (const image of document.images) {
                const rect = image.getBoundingClientRect();
                // An unsized image can have a zero-sized box at the origin until decoded.
                if ((rect.right <= 0 && rect.left < 0) || (rect.bottom <= 0 && rect.top < 0) ||
                    rect.left >= innerWidth || rect.top >= innerHeight) continue;
                const style = getComputedStyle(image);
                if (style.display === "none" || style.visibility !== "visible" ||
                    style.opacity === "0" || !image.getClientRects().length) continue;
                // Failed images are terminal. An offscreen image must not delay the viewport.
                images.push(image.decode().catch(() => {}));
            }
            if (!await settle(images)) return false;
            if (!await paint()) return false;
            if (expired) break;
            scripts = pendingScripts();
        } while (scripts.length);
        return true;
    } finally {
        listeners.abort();
        clearTimeout(scriptTimer);
        clearTimeout(timer);
    }
}
