// The "Who We Are" page's words, kept apart from its layout so they can be checked against the wording
// Chris gave (2026-12-20) and changed without touching the page.  Do not reword anything here.
//
// A value of null is one Chris has not supplied yet.  The page shows it as a marked placeholder, in
// the words of his draft ("[my reason, to follow]"), so an unfinished page cannot pass for a finished one.

export interface Linked {
    text: string;
    href: string;
}

export const WHO_WE_ARE = {
    title: 'Who We Are',

    intro: 'My name is Chris Nogradi. My family and I live in North Alabama, and the Goat Yard Archive is our work.',

    // "I began it because [my reason, to follow], and I wanted it back ..."
    reasonBefore: 'I began it because ',
    reason: null as string | null,
    reasonPlaceholder: '[my reason, to follow]',
    reasonAfter:
        ', and I wanted it back in the hands of ordinary readers: free, searchable, and faithful to the page. ' +
        'I also began it hoping to find other Christians who love the old Baptist writers as we do. ' +
        'If that is you, we would be glad to know you.',

    believeLead: 'What we believe.',
    believe:
        'Our family, and this archive, hold to the Goat Yard Declaration of Faith, written by Gill in 1729 for his ' +
        'own congregation, the church this archive is named for. It is short and plain, and we find it sufficient.',
    readDeclaration: 'Read the Declaration.',

    churchLead: 'Our church.',
    // Chris's draft has "[link]" after this sentence; the church's name carries the link, so the words stay his.
    // The address is the one the previous Contact page gave.
    churchBefore: 'We are members of ',
    church: { text: 'Rogersville Baptist Church', href: 'https://www.rogersvillebaptistchurch.org/' } as Linked,
    churchAfter: ' in North Alabama.',

    printLead: 'In print.',
    print:
        'North Pass Press is a small press in our family, bringing Gill and other Baptist works to print in clean ' +
        'modern editions. The Baptist Standard Bearer has kept Gill and his contemporaries in print for decades, ' +
        'and this archive is prepared from their edition. We are grateful for their labor.',

    writeLead: 'Write to us.',
    writeBefore: 'Questions, corrections, or simply to say hello: ',
    // Supplied by Chris on 2026-12-20; it forwards to him.
    writeAddress: 'cnogradi@goatyardarchive.org' as string | null,
    writeAddressPlaceholder: '[address, to follow]',
    writeAfter: '. I read every message myself.',

    stayLead: 'Stay in touch.',
    getUpdates: 'Get updates by email',
    joinGathering: 'Join our monthly gathering',

    mistakeBefore: 'Found a mistake in the text or a wrong answer? ',
    tellUs: 'Tell us.',
    builtBy: ' The site is built and maintained by ',
    builder: { text: 'Edgy Solutions', href: 'https://www.edgy-solutions.com' } as Linked,
    builtByEnd: '.',
};

// Each "Stay in touch" link stays hidden until the thing it leads to exists (Chris, 2026-12-20).
// The sign-up arrives with the email-list pull request, the gathering with its own.
export const STAY_IN_TOUCH = {
    updatesSignup: false,
    monthlyGathering: false,
};
