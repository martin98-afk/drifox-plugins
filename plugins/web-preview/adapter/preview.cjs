// 在已审批的会话命令内执行。驱动从插件目录加载，页面只能访问当前项目可公开的静态资源。
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { spawnSync } = require("node:child_process");
const { setTimeout: sleep } = require("node:timers/promises");

const modules = path.join(__dirname, "..", "deps", process.platform, "preview", "node_modules");
const vendor = fs.existsSync(path.join(modules, "playwright-core")) ? modules : path.join(__dirname, "node_modules");
const { chromium } = require(path.join(vendor, "playwright-core"));
const origin = "https://preview.invalid/";
const viewport = { width: 1280, height: 720 };
const root = fs.realpathSync(process.cwd());
const extensions = new Set("html htm js mjs css svg jpg jpeg gif png webp avif woff woff2 ttf ico wasm webm mp4".split(" "));

function localFile(name) {
    if (!name || path.isAbsolute(name) || name.includes("\\") || name.includes(":") ||
        name.split("/").some(part => part.startsWith("."))) return;
    const file = fs.realpathSync(path.join(root, name));
    const rel = path.relative(root, file);
    if (path.isAbsolute(rel) || rel.split(path.sep).some(part => part.startsWith("."))) return;
    const stat = fs.statSync(file);
    if (stat.isFile() && stat.size <= 32 * 1024 * 1024 && extensions.has(path.extname(file).slice(1).toLowerCase())) {
        return file;
    }
}

async function serve(route) {
    try {
        const request = route.request();
        const url = new URL(request.url());
        if (url.origin + "/" === origin && request.method() === "GET") {
            const file = localFile(decodeURIComponent(url.pathname.slice(1)));
            if (file) {
                return await route.fulfill({ path: file, headers: {
                    "content-security-policy": "default-src 'self' data: blob: 'unsafe-inline'; object-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'self'",
                } });
            }
        }
    } catch { /* 不存在或无法读取的资源视为加载失败 */ }
    await route.abort().catch(() => {});
}

async function launch() {
    const options = [{ channel: "chrome" }, { channel: "msedge" }, {}];
    if (process.platform === "linux") {
        for (const executablePath of ["/usr/bin/chromium", "/usr/bin/chromium-browser", "/snap/bin/chromium"]) {
            if (fs.existsSync(executablePath)) options.unshift({ executablePath });
        }
    }
    let failure;
    for (const option of options) {
        try {
            return await chromium.launch({ ...option, headless: true, timeout: 8000 });
        } catch (error) {
            if (!/doesn't exist|not found|ENOENT|not installed/i.test(error.message)) failure ??= error;
        }
    }
    if (failure) throw failure;
    return null;
}

// 单独的空白页负责编码，不向待预览页面授予摄像头、桌面或文件读写权限。
async function record(browser, page, dest) {
    const encoder = await browser.newPage({ viewport });
    try {
        const ext = await encoder.evaluate(() => {
            const canvas = document.createElement("canvas");
            canvas.width = 1280;
            canvas.height = 720;
            const ctx = canvas.getContext("2d");
            const mp4 = "video/mp4;codecs=avc1.42001f";
            const mimeType = MediaRecorder.isTypeSupported(mp4) ? mp4 : "video/webm";
            const recorder = new MediaRecorder(canvas.captureStream(12), { mimeType });
            const result = new Promise((resolve, reject) => {
                recorder.onerror = () => reject(new Error("encoder error"));
                recorder.ondataavailable = ({ data }) => {
                    const reader = new FileReader();
                    reader.onload = () => resolve(reader.result.split(",")[1]);
                    reader.readAsDataURL(data);
                };
            });
            window.addFrame = async data => {
                const image = new Image();
                image.src = "data:image/jpeg;base64," + data;
                await image.decode();
                ctx.drawImage(image, 0, 0);
                if (recorder.state === "inactive") recorder.start();
            };
            window.finish = () => {
                recorder.stop();
                return Promise.race([result, new Promise((_, reject) => setTimeout(() => reject(new Error("encoder timeout")), 5000))]);
            };
            return mimeType === mp4 ? "mp4" : "webm";
        });
        const start = performance.now();
        for (let i = 0; i < 72 && performance.now() - start < 6000; i++) {
            await sleep(Math.max(0, start + i * 1000 / 12 - performance.now()));
            const frame = await page.screenshot({ type: "jpeg", quality: 89 });
            await encoder.evaluate(data => window.addFrame(data), frame.toString("base64"));
        }
        const data = Buffer.from(await encoder.evaluate(() => window.finish()), "base64");
        if (!data.length) throw new Error("empty video");
        fs.writeFileSync(path.join(dest, "motion." + ext), data, { flag: "wx" });
        if (ext === "webm") transcode(dest);
    } finally {
        await encoder.close();
    }
}

function transcode(dest) {
    const webm = path.join(dest, "motion.webm");
    const temp = path.join(dest, "encoding.mp4");
    const result = spawnSync(process.env.DRIFOX_FFMPEG || "ffmpeg", [
        "-nostdin", "-v", "error", "-n", "-protocol_whitelist", "file", "-i", webm,
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", temp,
    ], { timeout: 15000, windowsHide: true });
    if (result.status === 0 && fs.readFileSync(temp).toString("ascii", 4, 8) === "ftyp") {
        fs.renameSync(temp, path.join(dest, "motion.mp4"));
        fs.unlinkSync(webm);
    } else {
        fs.rmSync(temp, { force: true });
    }
}

async function gif(page, dest) {
    const { GIFEncoder, quantize, applyPalette } = require(path.join(vendor, "gifenc"));
    const jpeg = require(path.join(vendor, "jpeg-js"));
    const out = GIFEncoder();
    const start = performance.now();
    for (let i = 0; i < 36; i++) {
        await sleep(Math.max(0, start + i * 1000 / 6 - performance.now()));
        const { data, width } = jpeg.decode(await page.screenshot({ type: "jpeg", quality: 85 }), { useTArray: true });
        const pixels = new Uint8Array(640 * 360 * 4);
        for (let j = 0; j < pixels.length; j += 4) {
            const offset = (Math.floor(j / 2560) * width * 2 + (j / 4 % 640) * 2) * 4;
            pixels.set(data.subarray(offset, offset + 4), j);
        }
        const palette = quantize(pixels, 128);
        out.writeFrame(applyPalette(pixels, palette), 640, 360, { palette, delay: 167 });
    }
    out.finish();
    fs.writeFileSync(path.join(dest, "motion.gif"), out.bytes(), { flag: "wx" });
}

async function main() {
    const [name, folder, mode] = process.argv.slice(2);
    const file = localFile(name);
    if (!file || !/\.html?$/i.test(file) || !/^preview-[a-f0-9]{12}$/.test(folder) ||
        !["auto", "video", "image"].includes(mode)) throw new Error("无效的预览路径或模式");
    const dest = path.join(root, folder);
    const video = mode === "video" || (mode === "auto" &&
        /requestAnimationFrame|@keyframes|\.animate\(|setInterval\(/.test(fs.readFileSync(file).subarray(0, 524288).toString()));
    const browser = await launch();
    if (!browser) {
        console.log("DRIFOX_PREVIEW_NEEDS_BROWSER");
        return;
    }
    try {
        fs.mkdirSync(dest);
        const context = await browser.newContext({ viewport, acceptDownloads: false, serviceWorkers: "block" });
        await context.route("**/*", serve);
        await context.routeWebSocket("**/*", socket => socket.close());
        const page = await context.newPage();
        page.setDefaultTimeout(10000);
        page.on("popup", popup => popup.close().catch(() => {}));
        let errors = 0;
        page.on("pageerror", () => errors++);
        const response = await page.goto(origin + name.split("/").map(encodeURIComponent).join("/"), { waitUntil: "load" });
        if (!response?.ok()) throw new Error("页面加载失败");
        await sleep(1100);
        await page.screenshot({ path: path.join(dest, "preview.png") });
        if (video && !errors) {
            try {
                await record(browser, page, dest);
            } catch {
                try { await gif(page, dest); } catch { console.log("recording unavailable"); }
            }
        }
        await context.close();
        console.log((video ? "video" : "image") + ": page errors: " + errors);
    } finally {
        await browser.close();
    }
}

main().catch(error => {
    console.error(error.message.slice(0, 280));
    process.exitCode = 1;
});
