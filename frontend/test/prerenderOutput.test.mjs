// cd frontend && npm run build && node --experimental-strip-types --test test/prerenderOutput.test.mjs
// What a crawler is served.  Reads the built files in dist.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { ROUTES, canonicalFor } from '../src/siteRoutes.ts';

const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const RUNTIME_CONFIG = '<script id="runtime-config"></script>';
const built = (name) => {
    const file = here(`../dist/${name}`);
    assert.ok(existsSync(file), `dist/${name} is absent: run \`npm run build\` in frontend first`);
    return readFileSync(file, 'utf8');
};
const count = (html, pattern) => (html.match(pattern) ?? []).length;
const unescapeHtml = (s) => s
    .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
const rootOf = (html) => {
    const found = html.match(/<div id="root">([\s\S]*)<\/div>\s*(?:<!--[^>]*-->\s*)?(?:<script|<\/body>)/);
    assert.ok(found, 'no root element');
    return found[1];
};
const hasEveryLink = (root) => {
    // The Declaration is reached from Who We Are, and is not linked here while its text is to follow.
    for (const { path } of ROUTES.filter((r) => r.view !== 'declaration')) assert.ok(root.includes(`href="${path}"`), `no link to ${path}`);
};

for (const route of ROUTES) {
    const file = route.path === '/' ? 'index.html' : `${route.path.slice(1)}.html`;
    test(`${file} has its own head and readable text`, () => {
        const html = built(file);
        assert.equal(count(html, /<title>/g), 1);
        assert.equal(unescapeHtml(html.match(/<title>([^<]*)<\/title>/)[1]), route.title);
        assert.equal(count(html, /<meta name="description"/g), 1);
        assert.equal(unescapeHtml(html.match(/<meta name="description" content="([^"]*)"/)[1]), route.description);
        assert.equal(count(html, /<link rel="canonical"/g), 1);
        assert.ok(html.includes(`<link rel="canonical" href="${canonicalFor(route.view)}" />`), 'canonical');
        const root = rootOf(html);
        assert.ok(root.includes('<h1'), 'no h1');
        hasEveryLink(root);
        assert.equal(/<meta name="robots" content="noindex"/.test(html), root.includes('data-placeholder="true"'), 'noindex');
    });
}

test('the home page carries WebSite structured data', () => {
    const json = built('index.html').match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/);
    assert.ok(json, 'no JSON-LD');
    const data = JSON.parse(json[1]);
    assert.equal(data['@type'], 'WebSite');
    assert.equal(data.name, 'Dr. Voluminous');
    assert.equal(data.alternateName, 'Goat Yard Archive');
    assert.equal(data.url, canonicalFor('chat'));
    assert.equal(data.description, ROUTES[0].description);
});

test('index.html keeps the runtime-config script the container replaces, once', () => {
    assert.equal(built('index.html').split(RUNTIME_CONFIG).length - 1, 1);
});

test('404.html is not indexed, has no canonical and runs no script', () => {
    const html = built('404.html');
    assert.ok(html.includes('<title>Page Not Found | Dr. Voluminous</title>'));
    assert.match(html, /<meta name="robots" content="noindex"/);
    assert.doesNotMatch(html, /rel="canonical"/);
    assert.doesNotMatch(html, /<script/);
    const root = rootOf(html);
    assert.ok(root.includes('Page not found</h1>'));
    assert.ok(root.includes('There is no page at this address.'));
    hasEveryLink(root);
});

test('sitemap.xml lists the pages whose text is settled, not Who We Are, the Declaration or Privacy', () => {
    const locs = [...built('sitemap.xml').matchAll(/<loc>([^<]*)<\/loc>/g)].map((m) => m[1]);
    assert.deepEqual(locs, ['chat', 'about', 'terms'].map(canonicalFor));
});

test('robots.txt is a text file that names the sitemap', () => {
    const robots = built('robots.txt');
    assert.match(robots, /^Sitemap: https:\/\/goatyardarchive\.org\/sitemap\.xml$/m);
    assert.doesNotMatch(robots, /</);
});
