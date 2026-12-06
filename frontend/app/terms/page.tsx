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
const JURISDICTION_CITY = "[CITY]";

export default function TermsPage() {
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
            TERMS OF <br /> SERVICE
          </h1>
          <p className="text-sm font-bold text-white/50 uppercase tracking-widest">
            LAST UPDATED: {LAST_UPDATED}
          </p>
        </div>

        <div className="space-y-6 text-white/80 font-medium leading-relaxed">
          <p>
            These Terms govern your use of Tibbit, a campus-only marketplace operated by {OPERATOR_NAME}. By creating an account you agree to them and to our Privacy Policy.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">1. Eligibility</h2>
          <ul className="list-disc pl-6 space-y-2">
            <li>You must be 18 or older and a current student with a working email address from a university supported on Tibbit.</li>
            <li>One account per person. The details you give us must be accurate and your own.</li>
          </ul>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">2. Your Account</h2>
          <p>
            Keep your password private. You are responsible for what happens on your account. Tell us right away if you think someone else has accessed it.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">3. Tibbit Is Not a Party to Your Trades</h2>
          <p>
            Tibbit helps students find each other. Every sale or service is an agreement directly between the buyer and the seller. Tibbit does not hold money, process payments, inspect items or guarantee their quality, safety, legality or delivery. University email verification confirms someone is a student; it does not guarantee how they will behave.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">4. Meetups and Exchange Codes</h2>
          <ul className="list-disc pl-6 space-y-2">
            <li>When you start a trade you agree a meetup time. Meet in a safe, public place on campus.</li>
            <li>Each of you gets a one-time exchange code. Give yours to the other person in person, at the handoff, and never before.</li>
            <li>Enter the other person’s code only once you have what you agreed to receive. Entering it confirms the handoff on your side. When both sides have entered codes, the trade is complete and stock is updated.</li>
            <li>A pending trade reserves the item. It expires automatically 24 hours after the meetup time if no handoff is confirmed.</li>
          </ul>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">5. No-Shows</h2>
          <ul className="list-disc pl-6 space-y-2">
            <li>If you agree to a meetup and do not turn up, the other person can report a no-show starting 30 minutes after the meetup time, as long as no exchange code was entered.</li>
            <li>Each no-show is shown on your profile and lowers your reputation score. With 3 or more, you cannot start or join new trades.</li>
            <li>Only report a no-show if you were there and the other person never came. False reports break these Terms. If you think a report against you is wrong, contact us and we will review it.</li>
          </ul>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">6. What You Can’t List or Do</h2>
          <ul className="list-disc pl-6 space-y-2">
            <li>Anything illegal, stolen or counterfeit; weapons; drugs, alcohol, tobacco or vapes; prescription medicines; animals.</li>
            <li>Completing graded assignments, exams or applications on someone else’s behalf. Tutoring and feedback are fine.</li>
            <li>Fake or misleading listings, scams, spam, harassment or hate.</li>
            <li>Getting around campus restrictions, scraping the site, or trying to break or bypass its security.</li>
          </ul>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">7. Your Content</h2>
          <p>
            You keep ownership of what you post. You give Tibbit permission to store and show it as needed to run the service. You must have the right to post any photo or text you upload. We may remove content that breaks these Terms.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">8. Reviews</h2>
          <p>Reviews must be honest and about the trade itself. Do not offer or demand reviews in exchange for anything.</p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">9. Suspension</h2>
          <p>
            We may limit, suspend or close accounts that break these Terms or put other students at risk. You can stop using Tibbit and ask us to delete your account at any time.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">10. Disclaimer</h2>
          <p>
            Tibbit is provided “as is”. We work to keep it available and secure but cannot promise it will always be error-free or uninterrupted.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">11. Limitation of Liability</h2>
          <p>
            To the extent the law allows, Tibbit is not liable for losses arising from trades between users, from items or services exchanged, or from indirect or consequential damages. Nothing in these Terms limits liability that cannot be limited by law.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">12. Changes</h2>
          <p>
            We may update these Terms. We will change the date above, and notify you by email or in the app before significant changes take effect. Continuing to use Tibbit after that means you accept them.
          </p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">13. Governing Law</h2>
          <p>These Terms are governed by the laws of India. Courts at {JURISDICTION_CITY} have jurisdiction.</p>

          <h2 className="text-2xl font-black uppercase text-white mt-12 mb-4">14. Grievance Officer and Contact</h2>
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