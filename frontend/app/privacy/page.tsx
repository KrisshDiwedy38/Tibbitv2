"use client";

import { useState } from "react";
import Link from "next/link";
import Footer from "@/components/layout/Footer";
import ContactModal from "@/components/modals/ContactModal";
import ReportBugModal from "@/components/modals/ReportBugModal";

type ModalType = "contact" | "bug" | null;
// Fill these in before this page goes live. Placeholders are deliberately visible.
// India's IT Rules, 2021 require a named Grievance Officer with contact details.
const LAST_UPDATED = "NOVEMBER 2026";
const OPERATOR_NAME = "[OPERATOR: your name or registered entity]";
const GRIEVANCE_OFFICER = "[GRIEVANCE OFFICER: name, email address]";

export default function PrivacyPage() {
  const [activeModal, setActiveModal] = useState<ModalType>(null);
  const closeModal = () => setActiveModal(null);

  return (
    <div className="min-h-screen bg-background text-on-background font-['Space_Grotesk'] selection:bg-tertiary selection:text-black">
      {/* Header */}
      <header className="fixed top-0 left-0 right-0 z-50 px-4 sm:px-8 py-4 sm:py-6 border-b-4 border-black bg-background flex justify-between items-center neo-shadow-primary">
        <Link href="/" className="flex items-center hover:-translate-y-1 transition-transform">
          <img src="/images/tibbit-logo-small.png" alt="Tibbit" className="h-8 sm:h-10 w-auto" />
        </Link>
        <Link
          href="/"
          className="bg-black text-secondary px-4 py-2 sm:px-6 sm:py-2.5 font-black uppercase text-xs sm:text-sm tracking-widest hover:bg-neutral-800 transition-colors"
        >
          BACK HOME
        </Link>
      </header>

      {/* Main Content */}
      <main className="pt-32 pb-24 px-6 sm:px-12 md:px-20 max-w-4xl mx-auto space-y-8">
        <div className="space-y-4">
          <h1 className="text-4xl sm:text-6xl md:text-7xl font-black uppercase tracking-tighter italic">
            PRIVACY <br /> POLICY
          </h1>
          <p className="text-sm font-bold text-white/50 uppercase tracking-widest">
            LAST UPDATED: {LAST_UPDATED}
          </p>
        </div>

        <div className="space-y-6 text-white/80 font-medium leading-relaxed">
          <p>
            Tibbit is a marketplace only for verified university students. This policy explains what we collect when you use Tibbit, why, who can see it, how long we keep it, and the rights you have under India’s Digital Personal Data Protection Act, 2023. Tibbit is operated by {OPERATOR_NAME}.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">1. What We Collect</h2>
          <ul className="list-disc pl-6 space-y-2">
            <li><strong>Account:</strong> your name, university email address, password (stored only as a one-way hash, never readable by us) and your university.</li>
            <li><strong>Profile (optional):</strong> profile photo, bio, phone number and graduation year.</li>
            <li><strong>Listings:</strong> titles, descriptions, prices, photos and the location you enter.</li>
            <li><strong>Messages:</strong> the chats you have with other students.</li>
            <li><strong>Trades:</strong> agreed price, meetup time, status and when each side confirmed the handoff. Exchange codes are stored only as one-way hashes.</li>
            <li><strong>Reviews and no-show reports:</strong> ratings you give and receive, and how many times you were reported for not turning up to a meetup.</li>
            <li><strong>Technical data:</strong> your IP address, used briefly to limit repeated requests and protect accounts, and the request logs our hosting providers keep. We do not use advertising or analytics trackers.</li>
          </ul>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">2. Why We Use It</h2>
          <ul className="list-disc pl-6 space-y-2">
            <li>To confirm you are a student, with a one-time code sent to your university email.</li>
            <li>To keep the marketplace campus-only: you see listings and can trade only with students from your own university.</li>
            <li>To make trades safer: exchange codes, no-show reports and reputation scores.</li>
            <li>To prevent abuse, such as rate limits on sign-in and code requests.</li>
            <li>To send service emails (verification and password reset codes). We do not send marketing email without your consent.</li>
          </ul>
          <p>We do not sell your personal data or share it for advertising.</p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">3. Who Can See What</h2>
          <ul className="list-disc pl-6 space-y-2">
            <li><strong>Anyone with your profile link:</strong> your name, university, photo, bio, reviews, reputation score and no-show count.</li>
            <li><strong>Signed-in students at your university:</strong> the above, plus your active listings.</li>
            <li><strong>People you chat or trade with:</strong> your messages and your university email address.</li>
            <li><strong>Deleting a chat</strong> hides it for you only. The other person keeps their copy, which can also matter if a trade ends in a dispute.</li>
          </ul>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">4. Cookies</h2>
          <p>
            We use only the cookies needed to keep you signed in: an access cookie that lasts 15 minutes and a refresh cookie that lasts 7 days. Both are HttpOnly, so scripts on the page cannot read them. There are no advertising or analytics cookies.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">5. Service Providers</h2>
          <p>We use these providers to run Tibbit. They process data only to provide their service to us, and may store it in India or other countries.</p>
          <ul className="list-disc pl-6 space-y-2">
            <li><strong>Supabase:</strong> database and photo storage.</li>
            <li><strong>Vercel:</strong> website and API hosting.</li>
            <li><strong>Render:</strong> the real-time chat server.</li>
            <li><strong>Upstash:</strong> short-lived data such as rate-limit counters and one-time chat connection tickets.</li>
            <li><strong>Resend:</strong> sending verification and password reset emails.</li>
          </ul>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">6. Security</h2>
          <p>
            Traffic is encrypted with HTTPS. Passwords and one-time codes are stored only as hashes, sign-in and code requests are rate limited, and each campus’s listings are isolated. No system is perfectly secure, so please use a unique password and tell us right away if you notice anything wrong.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">7. How Long We Keep It</h2>
          <ul className="list-disc pl-6 space-y-2">
            <li>Account, profile, listings and messages: while your account is active.</li>
            <li>When you ask us to delete your account, we delete your data within 30 days, except trade records, reviews and no-show reports, which we keep for up to 1 year for safety and dispute handling, or longer if the law requires it.</li>
            <li>Rate-limit counters last minutes, and chat connection tickets last 30 seconds.</li>
          </ul>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">8. Your Rights</h2>
          <p>
            You can ask to access, correct or erase your personal data, withdraw consent, nominate someone to exercise these rights for you, and raise a grievance. You can edit most details on your profile page. For anything else, contact our Grievance Officer below. We acknowledge requests within 24 hours and aim to resolve them within 15 days. If you are not satisfied, you may complain to the Data Protection Board of India.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">9. Age</h2>
          <p>
            Tibbit is for university students aged 18 or older. We do not knowingly collect data from anyone under 18. If you believe a minor has an account, please contact us and we will remove it.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">10. Changes</h2>
          <p>
            If we change this policy we will update the date above, and for significant changes we will notify you by email or in the app before they take effect.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">11. Grievance Officer and Contact</h2>
          <p>{GRIEVANCE_OFFICER}</p>
          <p>You can also reach us through the Contact link at the bottom of this page.</p>
        </div>
      </main>

      <Footer
        onContactClick={() => setActiveModal("contact")}
        onBugClick={() => setActiveModal("bug")}
      />

      {/* Modals */}
      <ContactModal isOpen={activeModal === "contact"} onClose={closeModal} />
      <ReportBugModal isOpen={activeModal === "bug"} onClose={closeModal} />
    </div>
  );
}