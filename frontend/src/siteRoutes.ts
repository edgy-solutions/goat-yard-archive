// The site's addresses and what each one says in its <head>.  Pure data and functions with no imports:
// the app, the prerender script and the node tests all read it.

export const SITE_ORIGIN = 'https://goatyardarchive.org';
export const SITE_NAME = 'Dr. Voluminous';

export type View = 'chat' | 'about' | 'who' | 'declaration' | 'privacy' | 'terms';

export interface SiteRoute {
    view: View;
    path: string;
    title: string;
    description: string;
    // Left out of sitemap.xml while its new text waits in another pull request.
    heldFromSitemap?: true;
}

export const ROUTES: SiteRoute[] = [
    {
        view: 'chat',
        path: '/',
        title: "Search John Gill's Bible Commentary | Dr. Voluminous",
        description: "Ask a question and read answers drawn from John Gill's Exposition of the Entire Bible, with citations linked to scans of the printed pages.",
    },
    {
        view: 'about',
        path: '/about',
        title: 'About Dr. Voluminous, a John Gill Research Assistant',
        description: 'Dr. Voluminous is an AI-powered research assistant for the works of John Gill (1697–1771), the Particular Baptist pastor and theologian. About the project and its sources.',
    },
    {
        view: 'who',
        path: '/who-we-are',
        title: 'Who We Are | Dr. Voluminous',
        description: 'Who is behind the Goat Yard Archive and Dr. Voluminous, the John Gill commentary search, and how to write to us.',
        heldFromSitemap: true, // until #11 (Who We Are) is on main
    },
    {
        view: 'declaration',
        path: '/declaration',
        title: 'The Goat Yard Declaration of Faith | Dr. Voluminous',
        description: 'The Goat Yard Declaration of Faith, written by John Gill in 1729 for his own congregation.',
        heldFromSitemap: true, // until #11 is on main and the text is supplied
    },
    {
        view: 'privacy',
        path: '/privacy',
        title: 'Privacy Policy | Dr. Voluminous',
        description: 'The privacy policy for Dr. Voluminous, the John Gill commentary search at goatyardarchive.org.',
        heldFromSitemap: true, // until #27 (the new Privacy text) is on main
    },
    {
        view: 'terms',
        path: '/terms',
        title: 'Terms of Use | Dr. Voluminous',
        description: 'The terms of use for Dr. Voluminous, the John Gill commentary search at goatyardarchive.org.',
    },
];

export function routeFor(view: View): SiteRoute {
    return ROUTES.find(route => route.view === view) ?? ROUTES[0];
}

export function canonicalFor(view: View): string {
    return SITE_ORIGIN + routeFor(view).path;
}

export function viewFromLocation(pathname: string, search: string): View {
    let path = pathname.replace(/\/+$/, '').replace(/\.html$/, '');
    if (path === '' || path === '/index') path = '/';

    if (path !== '/') {
        return ROUTES.find(route => route.path === path)?.view ?? 'chat';
    }
    const named = new URLSearchParams(search).get('view');
    if (named === 'contact') return 'who'; // the old Contact page's address; Who We Are replaced it
    return ROUTES.find(route => route.view === named || route.path === `/${named}`)?.view ?? 'chat';
}
