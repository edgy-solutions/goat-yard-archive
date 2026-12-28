import React from 'react';
import { RECORDING_SENTENCE } from '../recordingTerms';

interface PrivacyProps {
    onClose: () => void;
    onOpenContact?: () => void;
}

const Privacy: React.FC<PrivacyProps> = ({ onClose, onOpenContact }) => {
    return (
        <div className="relative bg-[#FFFDF5] min-h-full">
            {/* Sticky Header */}
            <div className="sticky top-0 z-10 bg-[#EFEBE9] px-6 py-4 border-b border-[#D7CCC8] flex justify-between items-center shadow-sm">
                <h1 className="text-[#3E2723] font-serif font-bold text-xl uppercase tracking-wide">Privacy Policy</h1>
                <button
                    onClick={onClose}
                    className="text-[#81645A] hover:text-[#3E2723] flex items-center gap-2 font-bold px-3 py-1 rounded hover:bg-[#D7CCC8]/30 transition-colors"
                    title="Close"
                >
                    <span className="text-lg">✕</span>
                    <span className="text-sm uppercase tracking-wider">Close</span>
                </button>
            </div>

            <div className="max-w-4xl mx-auto px-6 py-12">

                {/* Date Header */}
                <div className="border-b border-[#D7CCC8] pb-6 mb-8">
                    <p className="text-[#81645A] font-serif italic">Last updated: December 31, 2025</p>
                </div>

                {/* Main Content */}
                <div className="prose prose-stone max-w-none text-[#5D4037] space-y-8 font-serif leading-relaxed">

                    <p>
                        This Privacy Notice for <strong>Edgy Solutions</strong> ("we," "us," or "our"),
                        describes how and why we might access, collect, store, use, and/or share ("process")
                        your personal information when you use our services ("Services"), including when you visit our website
                        at <strong>https://goatyardarchive.org</strong> or use the Dr. Voluminous application.
                    </p>

                    <section>
                        <h2 className="text-xl font-bold text-[#3E2723] mb-3 uppercase tracking-wider">1. WHAT INFORMATION DO WE COLLECT?</h2>
                        <p className="mb-2"><strong>Personal information you disclose to us</strong></p>
                        <p className="mb-4">We collect personal information that you voluntarily provide to us when you register on the Services, express an interest in obtaining information about us or our products and Services, or otherwise when you contact us.</p>
                        <ul className="list-disc pl-5 space-y-1 marker:text-[#81645A]">
                            <li>Usernames</li>
                            <li>Email addresses (Authentication Data)</li>
                            <li>Usage Data (Search queries, reading history)</li>
                        </ul>
                    </section>

                    {/* --- WHAT GOES WHERE: one short line per service; each must stay true to the code --- */}
                    <div className="bg-[#EFEBE9] border-l-4 border-[#8D6E63] p-6 my-6 rounded-r shadow-inner">
                        <h2 className="text-xl font-bold text-[#3E2723] mb-3 uppercase tracking-wider">2. WHAT GOES WHERE</h2>
                        <p className="mb-4">These are the outside services the site uses, and what each one gets.</p>
                        <ul className="list-disc pl-5 space-y-4 marker:text-[#81645A]">
                            <li>
                                <strong>Cloudflare</strong> delivers these pages and carries your searches to our server.
                                Like any web host, it sees your IP address.
                            </li>
                            <li>
                                <strong>Our AI provider (OpenRouter)</strong> gets the text of your question, with the passages we found for it, and writes the answer.
                                It does not get your IP address or your account.
                            </li>
                            <li>
                                <strong>Langfuse</strong> keeps a record of each search that gets an answer (your question, the answer, and technical details), so we can find and fix mistakes.
                                It does not get your IP address.
                                Langfuse keeps these records in the EU.
                                If you are signed in, it gets your account ID, not your name or email address.
                                If you rate an answer or report a problem with it, that is added to the record.
                                <span className="block mt-1 text-sm text-[#5D4037]/80">Records made before this change also hold the IP address of visitors who were not signed in.</span>
                            </li>
                            <li>
                                <strong>PostHog</strong> (analytics) records visits only of people who are signed in and have accepted our terms.
                                {' '}{RECORDING_SENTENCE}
                                {' '}It records the pages you view, what you click, and a replay of your screen.
                                What you type is hidden in the replay, and so is your question where the page shows it back to you.
                                It also gets your email address.
                                If you mark an answer as helpful, or use "Write to us" or "Report a problem", while signed in, PostHog gets only which kind of message it was and a reference to the answer's record, if there is one: never your question or what you wrote.
                                {' '}When you search, PostHog gets how many characters your question has, never its words.
                                <span className="block mt-1">
                                    If you are not signed in, nothing you do is recorded.
                                    While you are not signed in, this site makes no contact with PostHog and keeps no PostHog ID in your browser.
                                    PostHog starts only after you sign in and accept our terms.
                                </span>
                            </li>
                            <li>
                                <strong>Clerk</strong> runs our sign-in.
                                If you create an account or sign in, Clerk holds your email address and your login.
                            </li>
                            <li>
                                <strong>"Write to us" and "Report a problem"</strong>: what you write is stored in our database on Cloudflare (D1), and a copy goes to our private Slack channel.
                                We store the choice you picked, the time, and where you were on the site (the page, the passage on screen, and your search); after a failed search, also its error message.
                                If you give an email address for a reply, it is stored and shown with your message, and used only to answer you; it is never added to our email list.
                                We do not store your IP address or account with a message.
                            </li>
                        </ul>
                    </div>
                    {/* ----------------------------------- */}
                    {/* ----------------------------------- */}

                    <section>
                        <h2 className="text-xl font-bold text-[#3E2723] mb-3 uppercase tracking-wider">3. HOW DO WE PROCESS YOUR INFORMATION?</h2>
                        <p>We process your information to provide, improve, and administer our Services, communicate with you, for security and fraud prevention, and to comply with law. We may also process your information for other purposes with your consent.</p>
                    </section>

                    <section>
                        <h2 className="text-xl font-bold text-[#3E2723] mb-3 uppercase tracking-wider">4. WHEN AND WITH WHOM DO WE SHARE YOUR PERSONAL INFORMATION?</h2>
                        <p>Only with the services listed in section 2, and only what that section says each one gets.</p>
                    </section>

                    <section>
                        <h2 className="text-xl font-bold text-[#3E2723] mb-3 uppercase tracking-wider">5. DO WE USE COOKIES AND OTHER TRACKING TECHNOLOGIES?</h2>
                        <p>Analytics (PostHog) record nothing until you sign in and accept our terms. While you are not signed in, this site makes no contact with PostHog and keeps no PostHog ID in your browser. See section 2.</p>
                    </section>

                    <section>
                        <h2 className="text-xl font-bold text-[#3E2723] mb-3 uppercase tracking-wider">6. ARTIFICIAL INTELLIGENCE PRODUCTS</h2>
                        <p>We offer products, features, or tools powered by artificial intelligence (AI). All personal information processed using our AI Products is handled in line with this Privacy Notice. You acknowledge that AI outputs are generated probabilistically and may contain inaccuracies.</p>
                    </section>

                    <section>
                        <h2 className="text-xl font-bold text-[#3E2723] mb-3 uppercase tracking-wider">7. HOW DO WE HANDLE YOUR SOCIAL LOGINS?</h2>
                        <p>If you choose to register or log in to our Services using a social media account, we may have access to certain information about you. We will use the information we receive only for the purposes that are described in this Privacy Notice.</p>
                    </section>

                    <section>
                        <h2 className="text-xl font-bold text-[#3E2723] mb-3 uppercase tracking-wider">8. HOW LONG DO WE KEEP YOUR INFORMATION?</h2>
                        <p>We keep your information for as long as necessary to fulfill the purposes outlined in this Privacy Notice unless otherwise required by law. We retain account data for the duration of your account's existence. You may request deletion at any time.</p>
                    </section>

                    <section>
                        <h2 className="text-xl font-bold text-[#3E2723] mb-3 uppercase tracking-wider">9. HOW DO WE KEEP YOUR INFORMATION SAFE?</h2>
                        <p>We have implemented appropriate and reasonable technical and organizational security measures designed to protect the security of any personal information we process. However, no electronic transmission over the Internet can be guaranteed to be 100% secure.</p>
                    </section>

                    <section>
                        <h2 className="text-xl font-bold text-[#3E2723] mb-3 uppercase tracking-wider">10. DO WE COLLECT INFORMATION FROM MINORS?</h2>
                        <p>We do not knowingly collect data from or market to children under 18 years of age. By using the Services, you represent that you are at least 18.</p>
                    </section>

                    <section>
                        <h2 className="text-xl font-bold text-[#3E2723] mb-3 uppercase tracking-wider">11. YOUR PRIVACY RIGHTS</h2>
                        <p>Depending on your location (e.g., EEA, UK, Canada, various US states), you may have the right to request access to, correction of, or deletion of your personal information. To exercise these rights, please contact us.</p>
                    </section>

                    <section className="border-t border-[#D7CCC8] pt-8 mt-8">
                        <h2 className="text-xl font-bold text-[#3E2723] mb-3 uppercase tracking-wider">12. CONTACT US</h2>
                        <p className="mb-4">If you have questions or comments about this notice, you may contact us at:</p>
                        <div className="bg-[#EFEBE9] p-6 rounded text-[#5D4037] border border-[#D7CCC8]">
                            <p className="font-bold text-[#3E2723]">Edgy Solutions</p>
                            <p>Rogersville, AL 35652</p>
                            <p>United States</p>
                            <p className="mt-4"><strong>Email:</strong> <a href="mailto:privacy@goatyardarchive.org" className="text-amber-800 underline hover:text-amber-600">privacy@goatyardarchive.org</a></p>
                            <p><strong>Support:</strong> <button onClick={onOpenContact} className="text-amber-800 underline hover:text-[#3E2723] bg-transparent border-0 p-0 cursor-pointer">Contact Form</button></p>
                        </div>
                    </section>

                </div>
            </div>
        </div>
    );
};

export default Privacy;