// Evaluated in an isolated world. A stalled webfont or throttled frame must
// not consume the entire capture deadline.
async function waitForScreenshot() {
    let timer;
    const deadline = new Promise(resolve => {
        timer = setTimeout(() => resolve(false), 2000);
    });
    const frame = () => new Promise(resolve => requestAnimationFrame(() => resolve(true)));
    try {
        if (!await Promise.race([document.fonts.ready, deadline])) return false;
        if (!await Promise.race([frame(), deadline])) return false;
        return await Promise.race([frame(), deadline]);
    } finally {
        clearTimeout(timer);
    }
}
