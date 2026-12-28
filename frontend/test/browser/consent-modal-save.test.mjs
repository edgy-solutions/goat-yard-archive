// What a signed-in visitor sees when their account has no recorded consent: a full-screen "Update to Legal
// Terms" box.  When saving their answer fails (network, sign-in service), the button used to go back to
// "I Agree & Continue" and nothing said it had failed, so the click seemed to do nothing.  The box must say
// so in an alert, and the button must stay usable.
// The real AnalyticsManager component is built into a tiny page (test/browser/consent/) with its two imports
// (@clerk/clerk-react, posthog-js/react) pointed at stubs; the site's own build is not touched.
//   npm run build && node --test --test-concurrency=1 test/browser/consent-modal-save.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'vite';
import react from '@vitejs/plugin-react';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, 'consent');
const out = fs.mkdtempSync(path.join(os.tmpdir(), 'consent-dist-'));
// Removed when the process exits normally or on a throw: a failed build, a harness import that throws, a filtered or
// skipped test, a failed test or a browser close() that throws leave no temporary folder behind.  A process killed
// by a signal (SIGINT, SIGTERM, a --test-timeout kill) skips exit hooks and can still leave it in the temp folder.
process.on('exit', () => fs.rmSync(out, { recursive: true, force: true }));
const keyBefore = process.env.VITE_POSTHOG_KEY;
process.env.VITE_POSTHOG_KEY = 'phc_consentmodalsavetest';   // made up: the build only needs one to be set
try { await build({
    root, configFile: false, logLevel: 'error', plugins: [react()],
    // PostHog starts only for a signed-in visitor who has accepted, and only when the build has a key
    // (src/posthogStart.ts). Give the build a made-up key; posthog-js itself is a stub, so init sends nothing.
    // The exact-match pattern keeps 'posthog-js/react' on its own stub.
    resolve: { alias: [
        { find: '@clerk/clerk-react', replacement: path.join(root, 'clerk-stub.js') },
        { find: 'posthog-js/react', replacement: path.join(root, 'posthog-stub.js') },
        { find: /^posthog-js$/, replacement: path.join(root, 'posthog-core-stub.js') },
    ] },
    build: { outDir: out, emptyOutDir: true, minify: false },
}); } finally {
    // The key is for this build only: a later build in the same process must not see it.
    if (keyBefore === undefined) delete process.env.VITE_POSTHOG_KEY; else process.env.VITE_POSTHOG_KEY = keyBefore;
}
process.env.DIST = out;
const { openSite, DESKTOP } = await import('./harness.mjs');

test('when saving the answer fails, the box says so in an alert and the button works again; a retry that saves closes the box', async () => {
    let s;
    try {
        s = await openSite({ size: DESKTOP });   // inside try: if the browser fails to start, the temporary build is still removed
        const state = () => s.ev(`(()=>{const m=document.querySelector('.fixed.inset-0');if(!m)return null;
            const b=m.querySelector('button');const a=m.querySelector('[role=alert]');
            return {button:b.textContent.trim(),disabled:b.disabled,alert:a?a.textContent.trim():null,
              alertVisible:a?a.getBoundingClientRect().height>0:false,calls:window.__updateCalls||0}})()`);
        const before = await state();
        assert.ok(before, 'the consent box did not show');
        await s.press(await s.centreOf('.fixed.inset-0 button', 'I Agree & Continue'));
        let st;
        for (let k = 0; k < 30; k++) {   // up to 3 s for the failed save to settle
            st = await state();
            if (st && st.calls === 1 && !st.disabled && st.alert) break;
            await s.sleep(100);
        }
        assert.equal(st.calls, 1, 'the click did not try to save');
        assert.deepEqual({ button: st.button, disabled: st.disabled }, { button: 'I Agree & Continue', disabled: false },
            'the button is not usable again');
        assert.ok(st.alertVisible && /could not be saved/.test(st.alert),
            `after a failed save the box shows no error message: ${JSON.stringify(st)}`);
        assert.equal(await s.ev('window.__optIns || 0'), 0, 'tracking was switched on although nothing was saved');

        // The visitor tries again and this time the save goes through: the box closes, and stays closed once the
        // component has re-rendered with the updated user (that re-render is what switches tracking on).
        await s.press(await s.centreOf('.fixed.inset-0 button', 'I Agree & Continue'));
        let after;
        for (let k = 0; k < 30; k++) {
            after = await state();
            if (after === null && (await s.ev('window.__optIns || 0')) > 0) break;
            await s.sleep(100);
        }
        assert.equal(after, null, `after a retry that saved, the box is still open: ${JSON.stringify(after)}`);
        assert.equal(await s.ev('window.__updateCalls'), 2, 'the retry did not try to save');
        assert.equal(await s.ev('window.__optIns || 0'), 1, 'the updated user did not reach the component (tracking never switched on)');
        assert.equal(await s.ev('window.__phInits || 0'), 1, 'PostHog was not started exactly once before tracking was switched on');
        assert.equal(await s.ev('window.__optInsBeforeInit || 0'), 0, 'tracking was switched on before PostHog started');
        await s.sleep(1000);
        assert.equal(await state(), null, 'the box opened again after the answer was saved');
        // "Box gone" must not mean "page gone": the page and the component's root are still there, with no page errors.
        assert.equal(await s.ev(`!!document.querySelector("input[placeholder='Ask a question...']") && document.getElementById('root') !== null`), true,
            'the test page is no longer there');
        assert.deepEqual(s.errors, [], 'the page threw errors');
    } finally {
        try { if (s) await s.close(); } finally { fs.rmSync(out, { recursive: true, force: true }); }
    }
});
