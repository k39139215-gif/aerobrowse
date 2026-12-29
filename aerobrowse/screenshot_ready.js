// Evaluated in an isolated world. A stalled webfont or throttled frame must
// not consume the entire capture deadline.
async function waitForScreenshot(viewport = false) {
    let timer;
    const listeners = new AbortController();
    const deadline = new Promise(resolve => {
        timer = setTimeout(() => resolve(false), 2000);
    });
    const frame = () => new Promise(resolve => requestAnimationFrame(() => resolve(true)));
    const settle = promises => Promise.race([Promise.all(promises).then(() => true), deadline]);
    try {
        if (viewport) {
            const styles = [];
            for (const link of document.querySelectorAll('link[rel~="stylesheet" i][href]')) {
                if (link.disabled || link.sheet || (link.media && !matchMedia(link.media).matches)) continue;
                // A sheet that failed before this check has already fired its error event.
                if (document.readyState === "complete") continue;
                styles.push(new Promise(resolve => {
                    const options = {once: true, signal: listeners.signal};
                    link.addEventListener("load", resolve, options);
                    link.addEventListener("error", resolve, options);
                }));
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
        }
        if (!await settle([document.fonts.ready])) return false;
        if (!await Promise.race([frame(), deadline])) return false;
        return await Promise.race([frame(), deadline]);
    } finally {
        listeners.abort();
        clearTimeout(timer);
    }
}
