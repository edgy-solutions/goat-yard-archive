// Last step of `npm run build`: writes one HTML file per address, 404.html and sitemap.xml into dist.
import { existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const dist = (name) => here(`../dist/${name}`);

const PUBLIC_FILES = [
    'portraits/gill1.webp', 'portraits/gill2.webp', 'portraits/gill3.webp',
    'og-image.jpg', 'favicon.svg', 'apple-touch-icon.png', 'robots.txt',
];
const SEO_BLOCK = /<!--seo:start-->[\s\S]*?<!--seo:end-->/g;
const ROOT = '<div id="root"></div>';
const RUNTIME_CONFIG = '<script id="runtime-config"></script>';

const escapeHtml = (text) => text
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

// Replaces the one occurrence of `marker`.  The replacement is a function so `$` in content is safe.
function replaceOnce(html, marker, content) {
    const found = typeof marker === 'string' ? html.split(marker).length - 1 : (html.match(marker) ?? []).length;
    if (found !== 1) throw new Error(`prerender: expected ${marker} exactly once in dist/index.html, found ${found}`);
    return html.replace(marker, () => content);
}

try {
    const { render, renderNotFound, ROUTES, SITE_ORIGIN, SITE_NAME, canonicalFor } =
        await import('../dist-ssr/prerender.js');

    const missing = PUBLIC_FILES.filter((name) => !existsSync(dist(name)));
    if (missing.length) throw new Error(`prerender: missing from dist: ${missing.join(', ')}`);

    const template = readFileSync(dist('index.html'), 'utf8');
    replaceOnce(template, RUNTIME_CONFIG, RUNTIME_CONFIG);

    const headFor = (route) => {
        const url = canonicalFor(route.view);
        const meta = (kind, name, content) => `<meta ${kind}="${name}" content="${escapeHtml(content)}" />`;
        const lines = [
            `<title>${escapeHtml(route.title)}</title>`,
            meta('name', 'description', route.description),
            `<link rel="canonical" href="${escapeHtml(url)}" />`,
            meta('property', 'og:type', 'website'),
            meta('property', 'og:site_name', SITE_NAME),
            meta('property', 'og:title', route.title),
            meta('property', 'og:description', route.description),
            meta('property', 'og:url', url),
            meta('property', 'og:image', `${SITE_ORIGIN}/og-image.jpg`),
            meta('property', 'og:image:width', '1200'),
            meta('property', 'og:image:height', '630'),
            meta('property', 'og:image:alt', "Dr. Voluminous: John Gill's Exposition of the Bible, searchable. John Gill reaches for a book on his shelves, with a globe beside him."),
            meta('name', 'twitter:card', 'summary_large_image'),
        ];
        if (route.view === 'chat') {
            const data = {
                '@context': 'https://schema.org',
                '@type': 'WebSite',
                name: SITE_NAME,
                alternateName: 'Goat Yard Archive',
                url,
                description: route.description,
            };
            lines.push(`<script type="application/ld+json">${JSON.stringify(data).replace(/</g, '\\u003c')}</script>`);
        }
        return lines.join('\n  ');
    };

    const pageFrom = (head, body) => replaceOnce(
        replaceOnce(template, SEO_BLOCK, head), ROOT, `<div id="root">${body}</div>`);

    for (const route of ROUTES) {
        const file = route.path === '/' ? 'index.html' : `${route.path.slice(1)}.html`;
        const body = render(route.view);
        // A page still waiting for some of its words is served, but kept out of search results.
        const unfinished = body.includes('data-placeholder="true"');
        if (unfinished && !route.heldFromSitemap) throw new Error(`prerender: ${file} holds a placeholder but is in the sitemap`);
        const robots = unfinished ? '\n  <meta name="robots" content="noindex" />' : '';
        writeFileSync(dist(file), pageFrom(headFor(route) + robots, body));
    }

    // The 404 page is plain HTML: the app would show the search page at an address that does not exist.
    const notFound = pageFrom(
        '<title>Page Not Found | Dr. Voluminous</title>\n  <meta name="robots" content="noindex" />',
        renderNotFound(),
    )
        .replace(RUNTIME_CONFIG, () => '')
        .replace(/<script type="module"[^>]*><\/script>/g, () => '')
        .replace(/<link rel="modulepreload"[^>]*>/g, () => '');
    if (/<script/i.test(notFound)) throw new Error('prerender: 404.html still holds a script');
    writeFileSync(dist('404.html'), notFound);

    const urls = ROUTES.filter((route) => !route.heldFromSitemap).map((route) => `  <url><loc>${escapeHtml(canonicalFor(route.view))}</loc></url>`);
    writeFileSync(dist('sitemap.xml'), [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        ...urls,
        '</urlset>',
        '',
    ].join('\n'));
} finally {
    rmSync(here('../dist-ssr'), { recursive: true, force: true });
}
