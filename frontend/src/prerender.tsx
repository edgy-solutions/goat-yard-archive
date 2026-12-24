// Built for node (vite build --ssr) and run by scripts/prerender.mjs: the text each address serves
// before the app loads.  Nothing here may import Clerk or touch `window`.
import { renderToStaticMarkup } from 'react-dom/server';
import Brand from './components/Brand';
import Welcome from './components/Welcome';
import About from './pages/About';
import WhoWeAre from './pages/WhoWeAre';
import Declaration from './pages/Declaration';
import Privacy from './pages/Privacy';
import Terms from './pages/Terms';
import { routeFor, type View } from './siteRoutes.ts';

export { ROUTES, SITE_ORIGIN, SITE_NAME, canonicalFor } from './siteRoutes.ts';

const noop = () => { };

const NAV: [View, string][] = [
    ['chat', 'Home'],
    ['about', 'About'],
    ['who', 'Who We Are'],
    ['privacy', 'Privacy'],
    ['terms', 'Terms'],
];

function SiteNav() {
    return (
        <nav aria-label="Site" className="flex flex-wrap justify-center gap-4 py-4 text-xs font-ui text-[#8D6E63]">
            {NAV.map(([view, label]) => (
                <a key={view} href={routeFor(view).path} className="underline decoration-dotted hover:text-[#5D4037]">
                    {label}
                </a>
            ))}
        </nav>
    );
}

function page(view: View) {
    switch (view) {
        case 'about': return <About onClose={noop} />;
        case 'who': return <WhoWeAre onClose={noop} onOpenDeclaration={noop} onTellUs={noop} />;
        case 'declaration': return <Declaration onClose={noop} onBack={noop} />;
        case 'privacy': return <Privacy onClose={noop} onOpenContact={noop} />;
        case 'terms': return <Terms onClose={noop} />;
        case 'chat': return (
            <>
                <div className="p-4 lg:p-6 flex justify-center">
                    <Brand />
                </div>
                <Welcome onAsk={noop} />
            </>
        );
    }
}

export function render(view: View): string {
    return renderToStaticMarkup(<>{page(view)}<SiteNav /></>);
}

export function renderNotFound(): string {
    return renderToStaticMarkup(
        <>
            <div className="text-center px-4 pt-16">
                <h1 className="text-2xl font-bold text-[#4A3B32] mb-3">Page not found</h1>
                <p className="text-sm text-[#8D6E63] font-ui">There is no page at this address.</p>
            </div>
            <SiteNav />
        </>
    );
}
