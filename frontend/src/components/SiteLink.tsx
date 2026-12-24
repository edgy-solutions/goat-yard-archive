import React from 'react';
import { routeFor, type View } from '../siteRoutes.ts';

interface SiteLinkProps {
    view: View;
    onNavigate: () => void;
    className?: string;
    children: React.ReactNode;
}

// A real link, so it can be crawled and opened in a new tab.  A plain left click stays in the app.
export default function SiteLink({ view, onNavigate, className, children }: SiteLinkProps) {
    const handleClick = (event: React.MouseEvent) => {
        if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        onNavigate();
    };

    return (
        <a href={routeFor(view).path} onClick={handleClick} className={className}>
            {children}
        </a>
    );
}
