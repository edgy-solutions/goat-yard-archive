import { SignedIn, SignedOut, SignInButton, UserButton } from "@clerk/clerk-react";
import Brand from "./Brand";
import SiteLink from "./SiteLink";

interface HeaderProps {
    onOpenAbout: () => void;
    onOpenWhoWeAre: () => void;
}

export default function Header({ onOpenAbout, onOpenWhoWeAre }: HeaderProps) {
    return (
        <div className="header-container p-4 lg:p-6 border-b border-[#D7CCC8] bg-[#FDFBF7]/90 backdrop-blur-md flex justify-between items-center sticky top-0 z-50 shadow-[0_4px_12px_-4px_rgba(44,36,27,0.1)] transition-all">
            <Brand />

            <div className="header-right flex items-center">
                <nav className="header-nav flex text-xs font-bold font-sans uppercase tracking-wider text-[#8D6E63]">
                    <SiteLink view="about" onNavigate={onOpenAbout} className="hover:text-[#4A3B32] transition-colors">About</SiteLink>
                    <SiteLink view="who" onNavigate={onOpenWhoWeAre} className="hover:text-[#4A3B32] transition-colors">Who We Are</SiteLink>
                    {/* Future: Donate/Store Link */}
                </nav>

                <div className="header-separator h-4 w-px bg-[#E5E0D8]"></div>

                <div>
                    <SignedOut>
                        <SignInButton mode="modal">
                            <button className="bg-[#4A3B32] text-[#E6D5B8] px-4 py-1.5 rounded-full text-xs font-bold hover:bg-[#2C241B] transition-colors shadow-sm font-sans tracking-wide">
                                Sign In
                            </button>
                        </SignInButton>
                    </SignedOut>
                    <SignedIn>
                        <UserButton
                            appearance={{
                                elements: {
                                    avatarBox: "w-8 h-8 ring-2 ring-[#E5E0D8]"
                                }
                            }}
                        />
                    </SignedIn>
                </div>
            </div>
        </div>
    );
}
