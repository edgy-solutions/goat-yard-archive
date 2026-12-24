// node --experimental-strip-types --test frontend/test/siteRoutes.test.mjs
// Which page an address opens, and what each page is called.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ROUTES, SITE_ORIGIN, routeFor, canonicalFor, viewFromLocation } from '../src/siteRoutes.ts';

const VIEWS = ['chat', 'about', 'who', 'declaration', 'privacy', 'terms'];
const PATHS = ['/', '/about', '/who-we-are', '/declaration', '/privacy', '/terms'];
const PAGES = VIEWS.map((v, i) => [v, PATHS[i]]).slice(1);

test('the routes, their paths and canonical addresses', () => {
    assert.deepEqual(ROUTES.map((r) => r.view), VIEWS);
    assert.deepEqual(ROUTES.map((r) => r.path), PATHS);
    assert.equal(canonicalFor('chat'), 'https://goatyardarchive.org/');
    for (const [v, path] of PAGES) {
        assert.equal(routeFor(v).view, v);
        assert.equal(canonicalFor(v), SITE_ORIGIN + path);
    }
});

test('a known path opens its page, with a trailing slash or .html too', () => {
    for (const path of ['/', '/index.html']) assert.equal(viewFromLocation(path, ''), 'chat', path);
    for (const [v, own] of PAGES) {
        for (const path of [own, `${own}/`, `${own}.html`]) {
            assert.equal(viewFromLocation(path, ''), v, path);
        }
    }
});

test('?view= names a page on / only', () => {
    for (const v of VIEWS) {
        assert.equal(viewFromLocation('/', `?view=${v}`), v, v);
        assert.equal(viewFromLocation('/index.html', `?view=${v}`), v, v);
    }
    assert.equal(viewFromLocation('/', '?a=1&view=about&b=2'), 'about');
});

test('?view=contact and ?view=who-we-are open Who We Are', () => {
    for (const name of ['contact', 'who-we-are']) assert.equal(viewFromLocation('/', `?view=${name}`), 'who', name);
});

test('anything else is the search page', () => {
    assert.equal(viewFromLocation('/nowhere', ''), 'chat');
    assert.equal(viewFromLocation('/about/more', ''), 'chat');
    assert.equal(viewFromLocation('/', '?view=nothing'), 'chat');
    assert.equal(viewFromLocation('/', '?view='), 'chat');
    assert.equal(viewFromLocation('/nowhere', '?view=about'), 'chat');
});

test('a path wins over ?view=', () => {
    assert.equal(viewFromLocation('/about', '?view=terms'), 'about');
});

test('titles and descriptions are unique and not empty', () => {
    for (const key of ['title', 'description']) {
        const values = ROUTES.map((r) => r[key]);
        assert.ok(values.every((v) => v.trim()), key);
        assert.equal(new Set(values).size, ROUTES.length, key);
    }
});
