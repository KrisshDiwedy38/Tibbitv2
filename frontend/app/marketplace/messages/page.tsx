"use client";

import { useEffect, useState, useRef, Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useAuth } from "@/contexts/AuthContext";
import { api, extractDRFError } from "@/lib/api";
import { listingHref, formatListingPrice } from "@/lib/utils";
import Link from "next/link";
import VerifyExchangeModal from "@/components/modals/VerifyExchangeModal";
import ReviewModal from "@/components/modals/ReviewModal";
import ConfirmModal from "@/components/modals/ConfirmModal";
import { 
  MessageSquare, 
  Send, 
  Search, 
  Package, 
  ArrowLeft, 
  Loader2, 
  Check, 
  CheckCheck, 
  ExternalLink,
  User as UserIcon,
  Sparkles,
  ShieldCheck,
  KeyRound,
  Star,
  CheckCircle2,
  Handshake,
  Copy,
  XCircle,
  Trash2,
  X
} from "lucide-react";

interface OtherUser {
  id: number;
  username: string;
  name: string;
  email: string;
  avatar: string | null;
  university: string | null;
}

interface ContextDetails {
  id: number;
  slug?: string | null;
  title: string;
  price?: string;
  pricing_unit?: string;
  image?: string | null;
  status?: string;
  type: string;
}

interface LatestMessage {
  id: number;
  content: string;
  timestamp: string;
  sender: number;
  is_read: boolean;
}

interface Conversation {
  id: number;
  buyer: number;
  seller: number;
  buyer_email: string;
  seller_email: string;
  other_user: OtherUser;
  context_details: ContextDetails | null;
  context_object_str: string | null;
  unread_count: number;
  latest_message: LatestMessage | null;
  updated_at: string;
}

interface Message {
  id: number;
  conversation: number;
  sender: number;
  sender_email?: string;
  sender_name: string;
  sender_avatar: string | null;
  content: string;
  is_read: boolean;
  timestamp: string;
}

interface TransactionData {
  id: number;
  seller: number;
  seller_email: string;
  seller_name: string;
  seller_avatar: string | null;
  buyer: number;
  buyer_email: string;
  buyer_name: string;
  buyer_avatar: string | null;
  listing: number;
  listing_title: string;
  listing_image: string | null;
  agreed_price: string;
  status: 'pending' | 'completed' | 'cancelled' | 'disputed' | 'no_show' | 'expired';
  meetup_at: string | null;
  can_report_no_show: boolean;
  no_show_reported_by: number | null;
  seller_verified: boolean;
  buyer_verified: boolean;
  i_verified: boolean;
  other_party_verified: boolean;
  my_code_issued: boolean;
  my_otp?: string | null; // only on the create response; codes are stored hashed and never re-sent
  has_reviewed: boolean;
  created_at: string;
  completed_at: string | null;
}

// "YYYY-MM-DDTHH:mm" in local time, the format <input type="datetime-local"> uses.
function toLocalInputValue(date: Date) {
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function closedTradeMessage(trade: TransactionData, myId?: number) {
  if (trade.status === "expired") return "Trade expired without a handoff.";
  if (trade.status === "no_show") {
    return trade.no_show_reported_by === myId
      ? "You reported a no-show. The trade is closed."
      : "This trade was closed: you were reported as not turning up.";
  }
  return "Trade was cancelled before verification.";
}

function MessagesContent() {
  const { user } = useAuth();
  const searchParams = useSearchParams();

  const conversationParam = searchParams.get("conversation");
  const sellerParam = searchParams.get("seller");
  const listingParam = searchParams.get("listing");

  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [selectedConversation, setSelectedConversation] = useState<Conversation | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [inputMessage, setInputMessage] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  
  const [isLoadingConversations, setIsLoadingConversations] = useState(true);
  const [isLoadingMessages, setIsLoadingMessages] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [sendMessageError, setSendMessageError] = useState<string | null>(null);
  const [showMobileChat, setShowMobileChat] = useState(false);
  const [socketLive, setSocketLive] = useState(false);

  // Layer 5: Exchange & Review States
  const [activeTransaction, setActiveTransaction] = useState<TransactionData | null>(null);
  const [isLoadingTransaction, setIsLoadingTransaction] = useState(false);
  const [isInitiatingTrade, setIsInitiatingTrade] = useState(false);
  const [isCancellingTrade, setIsCancellingTrade] = useState(false);
  const [tradeActionError, setTradeActionError] = useState<string | null>(null);
  const [isCancelConfirmOpen, setIsCancelConfirmOpen] = useState(false);
  const [isVerifyModalOpen, setIsVerifyModalOpen] = useState(false);
  const [isReviewModalOpen, setIsReviewModalOpen] = useState(false);
  const [copiedOtp, setCopiedOtp] = useState(false);
  // The server shows each code once, so it lives only in memory, tagged with its
  // trade id so a code is never displayed against a different trade.
  const [myCode, setMyCode] = useState<{ tradeId: number; code: string } | null>(null);
  const [isFetchingCode, setIsFetchingCode] = useState(false);
  // Agreed meetup time for a new trade (required by the API); defaults to an hour from now.
  const [meetupAt, setMeetupAt] = useState(() => toLocalInputValue(new Date(Date.now() + 60 * 60 * 1000)));
  const [isNoShowConfirmOpen, setIsNoShowConfirmOpen] = useState(false);
  const [isReportingNoShow, setIsReportingNoShow] = useState(false);

  // Delete conversation
  const [isDeleteConfirmOpen, setIsDeleteConfirmOpen] = useState(false);
  const [isDeletingConversation, setIsDeletingConversation] = useState(false);
  const [deleteConversationError, setDeleteConversationError] = useState<string | null>(null);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const lastInitKeyRef = useRef<string | null>(null);
  const partnerName = selectedConversation?.other_user?.name || "Peer";
  const partnerFirstName = partnerName.split(" ")[0];
  const isCurrentUserSeller = Boolean(
    selectedConversation && (selectedConversation.seller === user?.id || (user?.email && selectedConversation.seller_email === user.email))
  );
  const partnerRole = isCurrentUserSeller ? "buyer" : "seller";

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  // Fetch all conversations
  const fetchConversations = async (selectId?: number) => {
    try {
      const res = await api.get("/api/messaging/conversations/");
      const data: Conversation[] = res.data.results || res.data;
      setConversations(data);

      if (selectId) {
        const found = data.find(c => c.id === selectId);
        if (found) {
          setSelectedConversation(found);
          setShowMobileChat(true);
        }
      } else if (!selectedConversation && data.length > 0 && !conversationParam) {
        if (window.innerWidth >= 768) {
          setSelectedConversation(data[0]);
        }
      }
    } catch (err) {
      console.error("Failed to load conversations", err);
    } finally {
      setIsLoadingConversations(false);
    }
  };

  // A message can arrive twice (the socket push and the REST send response), so
  // append by id only once.
  const addMessage = (message: Message) => {
    setMessages(prev => (prev.some(m => m.id === message.id) ? prev : [...prev, message]));
  };

  // Fetch messages for active conversation
  const fetchMessages = async (conversationId: number, isInitial = false) => {
    if (isInitial) setIsLoadingMessages(true);
    try {
      const res = await api.get(`/api/messaging/conversations/${conversationId}/messages/`);
      const data: Message[] = res.data;
      setMessages(data);
      if (isInitial) {
        setTimeout(scrollToBottom, 50);
      }
    } catch (err) {
      console.error("Failed to load messages", err);
    } finally {
      if (isInitial) setIsLoadingMessages(false);
    }
  };

  // Fetch transaction context for current conversation
  const fetchTransactionContext = async (isInitial = false) => {
    if (!selectedConversation?.context_details?.id) {
      setActiveTransaction(null);
      return;
    }

    try {
      if (isInitial) setIsLoadingTransaction(true);
      const res = await api.get(`/api/transactions/for_context/?listing_id=${selectedConversation.context_details.id}&other_user_id=${selectedConversation.other_user.id}`);
      const transaction = res.data?.transaction ?? res.data;
      if (transaction?.id) {
        setActiveTransaction(transaction);
      } else {
        setActiveTransaction(null);
      }
    } catch (err) {
      console.error("Failed to load transaction context", err);
    } finally {
      if (isInitial) setIsLoadingTransaction(false);
    }
  };

  // Initial load and URL param handling — runs once; conversation switches after
  // this are handled purely via local state (see handleSelectConversation) so they
  // never re-trigger this effect or refetch the conversation list.
  useEffect(() => {
    // Keyed on the params rather than a one-shot flag: a fresh "Message Seller"
    // click while this page is already mounted (Next.js reuses the component
    // across param-only navigations to the same route) changes conversationParam
    // and must re-run; only truly repeated renders with the same params skip.
    const initKey = `${conversationParam ?? ""}|${sellerParam ?? ""}|${listingParam ?? ""}`;
    if (lastInitKeyRef.current === initKey) return;
    lastInitKeyRef.current = initKey;

    const init = async () => {
      if (sellerParam) {
        try {
          const res = await api.post("/api/messaging/conversations/", {
            seller: sellerParam,
            listing: listingParam || undefined
          });
          const newConv: Conversation = res.data;
          await fetchConversations(newConv.id);
          setSelectedConversation(newConv);
          setShowMobileChat(true);
          return;
        } catch (err) {
          console.error("Failed to init conversation from params", err);
        }
      }

      const targetId = conversationParam ? parseInt(conversationParam, 10) : undefined;
      await fetchConversations(targetId);
    };

    init();
  }, [conversationParam, sellerParam, listingParam]);

  // Load messages and transaction whenever selected conversation changes
  useEffect(() => {
    if (selectedConversation) {
      fetchMessages(selectedConversation.id, true);
      fetchTransactionContext(true);
      setDeleteConversationError(null);
      setTradeActionError(null);
      setSendMessageError(null);
    }
  }, [selectedConversation?.id]);

  // Live messages over a WebSocket. If the socket can't open (no socket server
  // configured, server asleep, Redis down) or drops, socketLive stays false and the
  // 8 s polling below keeps the chat working.
  useEffect(() => {
    const conversationId = selectedConversation?.id;
    const wsBase = (
      process.env.NEXT_PUBLIC_CHAT_WS_URL ||
      (window.location.hostname === "localhost" ? "ws://localhost:8000" : "")
    ).replace(/\/$/, "");
    if (!conversationId || !wsBase) return;

    let socket: WebSocket | null = null;
    let cancelled = false;

    (async () => {
      try {
        // The socket server is on another domain and never sees our auth cookie,
        // so the API (which does) hands out a single-use, 30-second ticket.
        const res = await api.post(`/api/messaging/conversations/${conversationId}/ws_ticket/`);
        if (cancelled) return;
        socket = new WebSocket(`${wsBase}/ws/chat/${conversationId}/?ticket=${encodeURIComponent(res.data.ticket)}`);
        socket.onopen = () => setSocketLive(true);
        socket.onclose = () => setSocketLive(false);
        socket.onmessage = (event) => {
          let data: any;
          try {
            data = JSON.parse(event.data);
          } catch {
            return;
          }
          if (data?.type !== "message") return;
          addMessage(data as Message);
          // A message from the other person: re-fetch once so it is marked read
          // server-side and the unread badge clears, same as when polling.
          if (data.sender !== user?.id) fetchMessages(conversationId, false);
        };
      } catch {
        // No ticket: stay on polling.
      }
    })();

    return () => {
      cancelled = true;
      setSocketLive(false);
      socket?.close();
    };
  }, [selectedConversation?.id]);

  // Polling: messages only while the socket is down; the trade banner always.
  useEffect(() => {
    const interval = setInterval(() => {
      if (selectedConversation && document.visibilityState === "visible") {
        if (!socketLive) fetchMessages(selectedConversation.id, false);
        if (!isVerifyModalOpen && !isReviewModalOpen) {
          fetchTransactionContext(false);
        }
      }
    }, 8000);

    return () => clearInterval(interval);
  }, [selectedConversation?.id, isVerifyModalOpen, isReviewModalOpen, socketLive]);

  // Send message
  const handleSendMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inputMessage.trim() || !selectedConversation || isSending) return;

    const content = inputMessage.trim();
    setInputMessage("");
    setIsSending(true);
    setSendMessageError(null);

    try {
      const res = await api.post(`/api/messaging/conversations/${selectedConversation.id}/messages/`, {
        content
      });

      addMessage(res.data);
      setTimeout(scrollToBottom, 50);

      // Update sidebar preview
      setConversations(prev => prev.map(c => {
        if (c.id === selectedConversation.id) {
          return {
            ...c,
            latest_message: {
              id: res.data.id,
              content: res.data.content,
              timestamp: res.data.timestamp,
              sender: res.data.sender,
              is_read: false
            }
          };
        }
        return c;
      }));
    } catch (err: any) {
      console.error("Failed to send message", err);
      setInputMessage(content); // restore on error
      setSendMessageError(extractDRFError(err?.response?.data));
    } finally {
      setIsSending(false);
    }
  };

  // Initiate Trade
  const handleInitiateTrade = async () => {
    if (!selectedConversation?.context_details?.id || isInitiatingTrade) return;
    setIsInitiatingTrade(true);
    setTradeActionError(null);

    try {
      const isSeller = selectedConversation.seller === user?.id || (user?.email && selectedConversation.seller_email === user.email);
      const res = await api.post("/api/transactions/", {
        listing: selectedConversation.context_details.id,
        buyer: isSeller ? selectedConversation.other_user.id : undefined,
        agreed_price: selectedConversation.context_details.price || "0",
        meetup_at: meetupAt ? new Date(meetupAt).toISOString() : undefined
      });

      // The create response already carries the full transaction shape —
      // no need for the extra for_context round trip that follows a fresh select.
      setActiveTransaction(res.data);
      if (res.data.my_otp) setMyCode({ tradeId: res.data.id, code: res.data.my_otp });

      // Best-effort system message: the trade already succeeded above, so a
      // failure here is logged but not surfaced as a failed trade.
      try {
        const msgRes = await api.post(`/api/messaging/conversations/${selectedConversation.id}/messages/`, {
          content: `🤝 Initiated safe on-campus trade. Verify 6-digit exchange codes when meeting in person to confirm!`
        });
        addMessage(msgRes.data);
      } catch (msgErr) {
        console.error("Trade started, but failed to post the system message", msgErr);
      }
    } catch (err: any) {
      console.error("Failed to initiate trade", err?.response?.status, err?.response?.data, err);
      setTradeActionError(extractDRFError(err?.response?.data));
    } finally {
      setIsInitiatingTrade(false);
    }
  };

  // Cancel Trade (available to either party while verification is still pending)
  const handleCancelTrade = async () => {
    if (!activeTransaction || isCancellingTrade) return;
    setIsCancellingTrade(true);
    setTradeActionError(null);

    try {
      const res = await api.post(`/api/transactions/${activeTransaction.id}/cancel/`);
      setActiveTransaction(res.data.transaction);
      setIsCancelConfirmOpen(false);

      if (selectedConversation) {
        try {
          const msgRes = await api.post(`/api/messaging/conversations/${selectedConversation.id}/messages/`, {
            content: `❌ Trade cancelled before exchange codes were verified.`
          });
          addMessage(msgRes.data);
        } catch (msgErr) {
          console.error("Trade cancelled, but failed to post the system message", msgErr);
        }
      }
    } catch (err: any) {
      console.error("Failed to cancel trade", err?.response?.status, err?.response?.data, err);
      setIsCancelConfirmOpen(false);
      setTradeActionError(extractDRFError(err?.response?.data));
    } finally {
      setIsCancellingTrade(false);
    }
  };

  // Delete conversation (backend rejects this while an unverified trade OTP is active)
  const handleDeleteConversation = async () => {
    if (!selectedConversation || isDeletingConversation) return;
    setIsDeletingConversation(true);
    setDeleteConversationError(null);

    try {
      await api.delete(`/api/messaging/conversations/${selectedConversation.id}/`);
      const deletedId = selectedConversation.id;
      setConversations(prev => prev.filter(c => c.id !== deletedId));
      setSelectedConversation(null);
      setShowMobileChat(false);
      setIsDeleteConfirmOpen(false);
      window.history.replaceState(null, "", "/marketplace/messages");
    } catch (err: any) {
      setIsDeleteConfirmOpen(false);
      setDeleteConversationError(extractDRFError(err?.response?.data));
    } finally {
      setIsDeletingConversation(false);
    }
  };

  // Issues a fresh code for me (the first time, or after losing it) and shows it once.
  const handleGetMyCode = async () => {
    if (!activeTransaction || isFetchingCode) return;
    setIsFetchingCode(true);
    setTradeActionError(null);
    try {
      const res = await api.post(`/api/transactions/${activeTransaction.id}/my_code/`);
      setMyCode({ tradeId: activeTransaction.id, code: res.data.code });
      setActiveTransaction(prev => (prev ? { ...prev, my_code_issued: true } : prev));
    } catch (err: any) {
      setTradeActionError(extractDRFError(err?.response?.data));
    } finally {
      setIsFetchingCode(false);
    }
  };

  // The party who turned up reports that the other didn't (allowed from 30 min after the meetup).
  const handleReportNoShow = async () => {
    if (!activeTransaction || isReportingNoShow) return;
    setIsReportingNoShow(true);
    setTradeActionError(null);
    try {
      const res = await api.post(`/api/transactions/${activeTransaction.id}/report_no_show/`);
      setActiveTransaction(res.data.transaction);
    } catch (err: any) {
      setTradeActionError(extractDRFError(err?.response?.data));
    } finally {
      setIsNoShowConfirmOpen(false);
      setIsReportingNoShow(false);
    }
  };

  const meetupInput = (
    <label className="flex items-center gap-1.5 text-[11px] font-bold text-on-surface-variant shrink-0">
      Meetup
      <input
        type="datetime-local"
        value={meetupAt}
        min={toLocalInputValue(new Date())}
        onChange={(e) => setMeetupAt(e.target.value)}
        className="bg-surface border border-outline-variant/50 rounded-lg px-2 py-1 text-xs text-on-surface"
      />
    </label>
  );

  const handleCopyOtp = async (otp: string) => {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(otp);
      } else {
        const textArea = document.createElement("textarea");
        textArea.value = otp;
        textArea.style.position = "fixed";
        textArea.style.opacity = "0";
        document.body.appendChild(textArea);
        textArea.select();
        document.execCommand("copy");
        document.body.removeChild(textArea);
      }
      setCopiedOtp(true);
      setTimeout(() => setCopiedOtp(false), 2000);
    } catch (err) {
      console.error("Failed to copy OTP", err);
    }
  };

  const filteredConversations = conversations.filter(c => 
    c.other_user.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
    c.other_user.email.toLowerCase().includes(searchQuery.toLowerCase()) ||
    (c.context_details?.title && c.context_details.title.toLowerCase().includes(searchQuery.toLowerCase()))
  );

  return (
    <div className="space-y-3 animate-fade-in-up">
      <Link
        href="/marketplace"
        className="hidden md:inline-flex items-center gap-2 px-4 py-2 bg-surface-container border-2 border-outline-variant/30 rounded-xl text-sm font-bold text-on-surface-variant hover:text-primary hover:border-primary/50 hover:-translate-x-0.5 transition-all"
      >
        <ArrowLeft className="w-4 h-4" />
        Back to Feed
      </Link>

      <div className="bg-surface-container border-2 border-outline-variant/30 rounded-3xl overflow-hidden shadow-2xl flex flex-col h-[calc(100vh-190px)] min-h-[520px]">
      <div className="flex flex-1 overflow-hidden relative">
        {/* Left: Conversation List */}
        <div className={`w-full md:w-80 lg:w-96 border-r border-outline-variant/20 flex flex-col bg-surface-container ${
          showMobileChat ? "hidden md:flex" : "flex"
        }`}>
          {/* Inbox Search Bar */}
          <div className="p-4 border-b border-outline-variant/20 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-xl font-black text-on-surface uppercase tracking-tight flex items-center gap-2">
                <MessageSquare className="w-5 h-5 text-primary" />
                Messages
              </h2>
              <span className="text-xs font-bold text-on-surface-variant bg-surface px-2.5 py-1 rounded-full border border-outline-variant/30">
                {conversations.length} {conversations.length === 1 ? 'chat' : 'chats'}
              </span>
            </div>

            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-on-surface-variant" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search conversations..."
                className="w-full pl-9 pr-4 py-2 bg-surface border border-outline-variant/30 rounded-xl text-xs font-medium text-on-surface focus:outline-none focus:border-primary transition-colors"
              />
            </div>
          </div>

          {/* Conversations Scroll Area */}
          <div className="flex-1 overflow-y-auto divide-y divide-outline-variant/10">
            {isLoadingConversations ? (
              <div className="h-40 flex items-center justify-center">
                <Loader2 className="w-6 h-6 animate-spin text-primary" />
              </div>
            ) : filteredConversations.length === 0 ? (
              <div className="p-8 text-center space-y-2">
                <p className="text-sm font-bold text-on-surface">No conversations yet</p>
                <p className="text-xs text-on-surface-variant">
                  Browse the marketplace feed and click "Message Seller" to start chatting!
                </p>
              </div>
            ) : (
              filteredConversations.map((conv) => {
                const isSelected = selectedConversation?.id === conv.id;
                const latest = conv.latest_message;

                return (
                  <button
                    key={conv.id}
                    onClick={() => {
                      setSelectedConversation(conv);
                      setShowMobileChat(true);
                      // Sync the URL without going through Next's router — a router.replace()
                      // here re-triggers the useSearchParams Suspense boundary and refetches
                      // the whole conversation list, which looked like a full page reload.
                      window.history.replaceState(null, "", `/marketplace/messages?conversation=${conv.id}`);
                    }}
                    className={`w-full p-4 text-left flex items-start gap-3 transition-colors hover:bg-surface-container-highest/60 cursor-pointer ${
                      isSelected ? "bg-surface-container-highest border-l-4 border-primary" : ""
                    }`}
                  >
                    {/* User Avatar */}
                    <div className="relative shrink-0">
                      <div className="w-11 h-11 rounded-full bg-primary/20 flex items-center justify-center overflow-hidden border border-outline-variant/30">
                        {conv.other_user.avatar ? (
                          <img src={conv.other_user.avatar} alt="" className="w-full h-full object-cover" />
                        ) : (
                          <UserIcon className="w-5 h-5 text-primary" />
                        )}
                      </div>
                      {conv.unread_count > 0 && (
                        <span className="absolute -top-1 -right-1 w-5 h-5 bg-primary text-black font-black text-[10px] rounded-full flex items-center justify-center border-2 border-surface-container">
                          {conv.unread_count}
                        </span>
                      )}
                    </div>

                    {/* Chat Preview Info */}
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between mb-0.5">
                        <h4 className="font-bold text-sm text-on-surface truncate">
                          {conv.other_user.name}
                        </h4>
                        {latest && (
                          <span className="text-[10px] text-on-surface-variant font-medium shrink-0">
                            {new Date(latest.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                          </span>
                        )}
                      </div>

                      {/* Linked context item badge */}
                      {conv.context_details && (
                        <div className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-surface border border-outline-variant/20 text-[10px] font-bold text-primary mb-1 max-w-full truncate">
                          <Package className="w-3 h-3 shrink-0" />
                          <span className="truncate">{conv.context_details.title}</span>
                          {conv.context_details.price && (
                            <span className="text-on-surface ml-0.5 font-bold">{formatListingPrice(conv.context_details.price, conv.context_details.pricing_unit)}</span>
                          )}
                        </div>
                      )}

                      {/* Latest message snippet */}
                      <p className={`text-xs truncate ${conv.unread_count > 0 ? "font-bold text-on-surface" : "text-on-surface-variant font-medium"}`}>
                        {latest ? latest.content : "No messages yet"}
                      </p>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Right: Active Chat Area */}
        <div className={`flex-1 flex flex-col bg-surface ${
          !showMobileChat ? "hidden md:flex" : "flex"
        }`}>
          {selectedConversation ? (
            <>
              {/* Chat Top Header */}
              <div className="p-4 border-b border-outline-variant/20 flex items-center justify-between bg-surface-container shrink-0">
                <div className="flex items-center gap-3">
                  {/* Mobile Back Button */}
                  <button
                    onClick={() => setShowMobileChat(false)}
                    className="md:hidden p-1.5 rounded-lg hover:bg-surface-container-highest text-on-surface"
                  >
                    <ArrowLeft className="w-5 h-5" />
                  </button>

                  <Link
                    href={`/marketplace/users/${selectedConversation.other_user.username}`}
                    className="flex items-center gap-3 group hover:opacity-90 transition-opacity"
                  >
                    <div className="w-10 h-10 rounded-full bg-primary/20 flex items-center justify-center overflow-hidden border border-outline-variant/30 shrink-0 group-hover:scale-105 transition-transform">
                      {selectedConversation.other_user.avatar ? (
                        <img src={selectedConversation.other_user.avatar} alt="" className="w-full h-full object-cover" />
                      ) : (
                        <UserIcon className="w-5 h-5 text-primary" />
                      )}
                    </div>

                    <div>
                      <h3 className="font-bold text-sm text-on-surface flex items-center gap-1.5 group-hover:text-primary transition-colors">
                        {partnerName}
                        <ShieldCheck className="w-3.5 h-3.5 text-primary" />
                      </h3>
                      <p className="text-xs text-on-surface-variant font-medium">
                        {selectedConversation.other_user.university || "Verified Campus Peer"}
                      </p>
                    </div>
                  </Link>
                </div>

                <div className="flex items-center gap-2">
                  {/* Linked context card quick view */}
                  {selectedConversation.context_details && (
                    <Link
                      href={listingHref(selectedConversation.context_details.id, selectedConversation.context_details.slug)}
                      className="flex items-center gap-3 p-1.5 pr-3 bg-surface hover:bg-surface-container-highest border border-outline-variant/30 rounded-xl transition-all group"
                    >
                      {selectedConversation.context_details.image ? (
                        <img
                          src={selectedConversation.context_details.image}
                          alt=""
                          className="w-8 h-8 rounded-lg object-contain bg-surface-container-highest"
                        />
                      ) : (
                        <div className="w-8 h-8 rounded-lg bg-surface-container flex items-center justify-center text-on-surface-variant">
                          <Package className="w-4 h-4" />
                        </div>
                      )}
                      <div className="hidden sm:block text-left">
                        <p className="text-[11px] font-bold text-on-surface group-hover:text-primary transition-colors max-w-[120px] truncate">
                          {selectedConversation.context_details.title}
                        </p>
                        {selectedConversation.context_details.price && (
                          <p className="text-[10px] font-black text-primary font-['Space_Grotesk']">
                            {formatListingPrice(selectedConversation.context_details.price, selectedConversation.context_details.pricing_unit)}
                          </p>
                        )}
                      </div>
                      <ExternalLink className="w-3.5 h-3.5 text-on-surface-variant group-hover:text-primary shrink-0" />
                    </Link>
                  )}

                  <button
                    onClick={() => setIsDeleteConfirmOpen(true)}
                    title="Delete conversation"
                    className="p-2 rounded-xl hover:bg-error/10 text-on-surface-variant hover:text-error transition-colors shrink-0 cursor-pointer"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>

              {/* Delete-blocked warning (active trade OTP not yet verified) */}
              {deleteConversationError && (
                <div className="mx-4 mt-3 flex items-start gap-2 p-3 bg-error/10 border-2 border-error/30 rounded-xl text-xs font-bold text-error shrink-0">
                  <span className="flex-1">{deleteConversationError}</span>
                  <button onClick={() => setDeleteConversationError(null)} className="shrink-0 cursor-pointer">
                    <X className="w-4 h-4" />
                  </button>
                </div>
              )}

              {/* Trade action failure (initiate/cancel) */}
              {tradeActionError && (
                <div className="mx-4 mt-3 flex items-start gap-2 p-3 bg-error/10 border-2 border-error/30 rounded-xl text-xs font-bold text-error shrink-0">
                  <span className="flex-1">{tradeActionError}</span>
                  <button onClick={() => setTradeActionError(null)} className="shrink-0 cursor-pointer">
                    <X className="w-4 h-4" />
                  </button>
                </div>
              )}

              {/* Layer 5: Interactive On-Campus Exchange Banner */}
              {selectedConversation.context_details && (
                <div className="bg-surface-container border-b-2 border-outline-variant/30 p-3 sm:p-4 shrink-0 transition-all">
                  {activeTransaction ? (
                    activeTransaction.status === 'pending' ? (
                      /* Pending Transaction Bar */
                      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-surface border-2 border-primary/40 rounded-2xl p-3 sm:p-4 shadow-sm">
                        <div className="space-y-1">
                          <div className="flex items-center gap-2">
                            <span className="px-2 py-0.5 bg-primary/20 text-primary border border-primary/40 rounded text-[10px] font-black uppercase">
                              Campus Trade In Progress
                            </span>
                            <span className="text-xs font-black text-primary font-['Space_Grotesk']">
                              Agreed: ₹{parseFloat(activeTransaction.agreed_price).toLocaleString('en-IN')}
                            </span>
                          </div>

                          {activeTransaction.meetup_at && (
                            <p className="text-xs font-bold text-on-surface">
                              Meetup: {new Date(activeTransaction.meetup_at).toLocaleString()}
                            </p>
                          )}

                          <p className="text-xs text-on-surface-variant">
                            Share your code in person during meetup to verify the handoff:
                          </p>

                          {myCode && myCode.tradeId === activeTransaction.id ? (
                            <div className="space-y-1 pt-1">
                              <div className="flex items-center gap-2">
                                <span className="text-xs font-bold text-on-surface">Your Code:</span>
                                <span className="px-3 py-1 bg-primary text-black font-black text-base rounded-lg tracking-widest font-mono">
                                  {myCode.code}
                                </span>
                                <button
                                  onClick={() => handleCopyOtp(myCode.code)}
                                  className="p-1 rounded hover:bg-surface-container text-on-surface-variant hover:text-primary transition-colors text-xs flex items-center gap-1 font-bold cursor-pointer"
                                >
                                  {copiedOtp ? <Check className="w-3.5 h-3.5 text-primary" /> : <Copy className="w-3.5 h-3.5" />}
                                  {copiedOtp ? "Copied" : "Copy"}
                                </button>
                              </div>
                              <p className="text-[11px] text-on-surface-variant">
                                Shown only once. Note it down; if you lose it, get a new code.
                              </p>
                            </div>
                          ) : (
                            <button
                              onClick={handleGetMyCode}
                              disabled={isFetchingCode}
                              className="mt-1 flex items-center gap-1.5 px-3 py-1.5 bg-primary text-black border-2 border-black rounded-lg font-black text-xs uppercase tracking-tight cursor-pointer disabled:opacity-50"
                            >
                              {isFetchingCode ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <KeyRound className="w-3.5 h-3.5" />}
                              {activeTransaction.my_code_issued ? "Get a new code" : "Show my code"}
                            </button>
                          )}
                          {myCode?.tradeId !== activeTransaction.id && activeTransaction.my_code_issued && (
                            <p className="text-[11px] text-on-surface-variant">
                              Your earlier code still works if you noted it. A new code replaces it.
                            </p>
                          )}
                        </div>

                        <div className="flex items-center gap-2 self-end sm:self-center">
                          {activeTransaction.i_verified ? (
                            <span className="flex items-center gap-2 px-4 py-2.5 bg-primary/10 text-primary border-2 border-primary/30 rounded-xl font-black text-xs uppercase tracking-tight">
                              <Loader2 className="w-4 h-4 animate-spin" />
                              Waiting for {partnerRole} confirmation
                            </span>
                          ) : (
                            <button
                              onClick={() => setIsVerifyModalOpen(true)}
                              className="flex items-center gap-2 px-4 py-2.5 bg-primary-container text-on-primary-container border-2 border-black rounded-xl font-black text-xs uppercase tracking-tight hover:translate-x-[1px] hover:translate-y-[1px] transition-all shadow-sm cursor-pointer"
                            >
                              <KeyRound className="w-4 h-4" />
                              Enter {partnerFirstName}'s Code
                            </button>
                          )}
                          {activeTransaction.can_report_no_show && (
                            <button
                              onClick={() => setIsNoShowConfirmOpen(true)}
                              disabled={isReportingNoShow}
                              className="flex items-center gap-1.5 px-3 py-2.5 bg-surface text-error border-2 border-error/40 rounded-xl font-black text-xs uppercase tracking-tight hover:bg-error/10 transition-all cursor-pointer disabled:opacity-50"
                            >
                              Report No-Show
                            </button>
                          )}
                          <button
                            onClick={() => setIsCancelConfirmOpen(true)}
                            disabled={isCancellingTrade}
                            className="flex items-center gap-1.5 px-3 py-2.5 bg-surface text-error border-2 border-error/40 rounded-xl font-black text-xs uppercase tracking-tight hover:bg-error/10 transition-all cursor-pointer disabled:opacity-50"
                          >
                            {isCancellingTrade ? (
                              <Loader2 className="w-4 h-4 animate-spin" />
                            ) : (
                              <XCircle className="w-4 h-4" />
                            )}
                            Cancel Trade
                          </button>
                        </div>
                      </div>
                    ) : activeTransaction.status === 'completed' ? (
                      /* Completed Transaction Bar */
                      <div className="flex items-center justify-between gap-3 bg-primary/10 border-2 border-primary/30 rounded-2xl p-3 sm:p-4">
                        <div className="flex items-center gap-2 text-primary font-bold text-xs">
                          <CheckCircle2 className="w-5 h-5" />
                          <span>Trade Completed on {activeTransaction.completed_at ? new Date(activeTransaction.completed_at).toLocaleDateString() : 'Campus'}!</span>
                        </div>

                        {!activeTransaction.has_reviewed ? (
                          <button
                            onClick={() => setIsReviewModalOpen(true)}
                            className="flex items-center gap-1.5 px-3 py-1.5 bg-primary text-black border-2 border-black rounded-xl font-black text-xs uppercase hover:scale-105 transition-transform cursor-pointer shadow-sm"
                          >
                            <Star className="w-3.5 h-3.5 fill-black" />
                            Leave Review
                          </button>
                        ) : (
                          <span className="text-[11px] font-bold text-primary flex items-center gap-1">
                            <Check className="w-3.5 h-3.5" /> Reviewed
                          </span>
                        )}
                      </div>
                    ) : ['cancelled', 'no_show', 'expired'].includes(activeTransaction.status) ? (
                      /* Closed Transaction Bar (cancelled / no-show / expired) */
                      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-error/10 border-2 border-error/30 rounded-2xl p-3 sm:p-4">
                        <div className="flex items-center gap-2 text-error font-bold text-xs">
                          <XCircle className="w-5 h-5" />
                          <span>{closedTradeMessage(activeTransaction, user?.id)}</span>
                        </div>

                        <div className="flex items-center gap-2 self-end sm:self-center">
                        {meetupInput}
                        <button
                          onClick={handleInitiateTrade}
                          disabled={isInitiatingTrade}
                          className="flex items-center gap-1.5 px-3 py-1.5 bg-primary-container text-on-primary-container border-2 border-black rounded-xl font-black text-xs uppercase tracking-tight hover:scale-105 transition-transform cursor-pointer shadow-sm disabled:opacity-50"
                        >
                          {isInitiatingTrade ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          ) : (
                            <>
                              <KeyRound className="w-3.5 h-3.5" />
                              Start New Trade
                            </>
                          )}
                        </button>
                        </div>
                      </div>
                    ) : null
                  ) : (
                    /* No Transaction Yet -> Option to Initiate */
                    <div className="flex items-center justify-between gap-3 bg-surface border border-outline-variant/30 rounded-2xl p-3">
                      <div className="text-xs text-on-surface-variant flex items-center gap-2">
                        <Handshake className="w-4 h-4 text-primary" />
                        <span>Ready to meet? Lock in a safe on-campus exchange with 6-digit OTP verification.</span>
                      </div>

                      {meetupInput}
                      <button
                        onClick={handleInitiateTrade}
                        disabled={isInitiatingTrade}
                        className="flex items-center gap-1.5 px-4 py-2 bg-primary-container text-on-primary-container border-2 border-black rounded-xl font-black text-xs uppercase tracking-tight hover:-translate-y-0.5 transition-all shadow-sm shrink-0 cursor-pointer disabled:opacity-50"
                      >
                        {isInitiatingTrade ? (
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        ) : (
                          <>
                            <KeyRound className="w-3.5 h-3.5" />
                            Initiate Safe Trade
                          </>
                        )}
                      </button>
                    </div>
                  )}
                </div>
              )}

              {/* Messages Feed */}
              <div className="flex-1 p-4 sm:p-6 overflow-y-auto space-y-4">
                {isLoadingMessages ? (
                  <div className="h-full flex items-center justify-center">
                    <Loader2 className="w-8 h-8 animate-spin text-primary" />
                  </div>
                ) : messages.length === 0 ? (
                  <div className="h-full flex flex-col items-center justify-center text-center p-8 space-y-3">
                    <div className="w-14 h-14 rounded-full bg-primary/10 flex items-center justify-center text-primary">
                      <Sparkles className="w-7 h-7" />
                    </div>
                    <h4 className="font-bold text-base text-on-surface">Start the conversation</h4>
                    <p className="text-xs text-on-surface-variant max-w-xs leading-relaxed">
                      Say hello to {partnerName} and ask questions or arrange a safe campus meetup.
                    </p>
                  </div>
                ) : (
                  messages.map((msg, index) => {
                    const isMyMessage = Boolean(
                      (user?.id && msg.sender === user.id) || 
                      (user?.email && msg.sender_email === user.email) ||
                      (user?.first_name && msg.sender_name.toLowerCase() === user.first_name.toLowerCase())
                    );
                    
                    return (
                      <div
                        key={msg.id || index}
                        className={`flex items-end gap-2 ${isMyMessage ? "justify-end" : "justify-start"}`}
                      >
                        {!isMyMessage && (
                          <div className="w-7 h-7 rounded-full bg-primary/20 flex items-center justify-center text-xs font-bold text-primary shrink-0 overflow-hidden mb-1">
                            {msg.sender_avatar ? (
                              <img src={msg.sender_avatar} alt="" className="w-full h-full object-cover" />
                            ) : (
                              msg.sender_name.charAt(0).toUpperCase()
                            )}
                          </div>
                        )}

                        <div className={`max-w-[75%] sm:max-w-md rounded-2xl px-4 py-2.5 space-y-1 ${
                          isMyMessage 
                            ? "bg-primary text-black rounded-br-none border-2 border-black shadow-sm"
                            : "bg-surface-container border border-outline-variant/30 text-on-surface rounded-bl-none shadow-sm"
                        }`}>
                          <p className="text-xs sm:text-sm font-medium leading-relaxed break-words whitespace-pre-wrap">
                            {msg.content}
                          </p>
                          <div className={`flex items-center gap-1 justify-end text-[10px] ${
                            isMyMessage ? "text-black/70 font-bold" : "text-on-surface-variant font-medium"
                          }`}>
                            <span>{new Date(msg.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
                            {isMyMessage && (
                              <CheckCheck className="w-3.5 h-3.5 stroke-[2.5]" />
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })
                )}
                <div ref={messagesEndRef} />
              </div>

              {/* Message send failure */}
              {sendMessageError && (
                <div className="mx-4 mt-3 flex items-start gap-2 p-3 bg-error/10 border-2 border-error/30 rounded-xl text-xs font-bold text-error shrink-0">
                  <span className="flex-1">{sendMessageError}</span>
                  <button onClick={() => setSendMessageError(null)} className="shrink-0 cursor-pointer">
                    <X className="w-4 h-4" />
                  </button>
                </div>
              )}

              {/* Message Composer Input */}
              <form onSubmit={handleSendMessage} className="p-4 border-t border-outline-variant/20 bg-surface-container shrink-0">
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    value={inputMessage}
                    onChange={(e) => setInputMessage(e.target.value)}
                    placeholder={`Message ${partnerName}...`}
                    className="flex-1 px-4 py-3 bg-surface border-2 border-outline-variant/30 rounded-2xl text-xs sm:text-sm font-medium text-on-surface focus:outline-none focus:border-primary transition-colors"
                  />

                  <button
                    type="submit"
                    disabled={!inputMessage.trim() || isSending}
                    className="p-3 bg-primary-container text-on-primary-container border-2 border-black rounded-2xl font-black hover:scale-105 active:scale-95 transition-transform disabled:opacity-50 disabled:hover:scale-100 shrink-0 cursor-pointer shadow-sm"
                    title="Send message"
                  >
                    {isSending ? (
                      <Loader2 className="w-5 h-5 animate-spin" />
                    ) : (
                      <Send className="w-5 h-5" />
                    )}
                  </button>
                </div>
              </form>
            </>
          ) : (
            <div className="h-full flex flex-col items-center justify-center text-center p-8 space-y-4">
              <div className="w-16 h-16 rounded-full bg-primary/10 flex items-center justify-center text-primary border-2 border-primary/20">
                <MessageSquare className="w-8 h-8" />
              </div>
              <div className="space-y-1 max-w-sm">
                <h3 className="text-xl font-black text-on-surface uppercase">Your Student Messages</h3>
                <p className="text-xs text-on-surface-variant leading-relaxed">
                  Select a conversation from the left or message a seller directly from any marketplace listing.
                </p>
              </div>
            </div>
          )}
        </div>
      </div>
      </div>

      {selectedConversation && (
        <ConfirmModal
          isOpen={isDeleteConfirmOpen}
          onClose={() => setIsDeleteConfirmOpen(false)}
          onConfirm={handleDeleteConversation}
          title="Delete for you"
          message={`Delete this chat for you? ${partnerName} will still see the full conversation. If they message you again, the chat comes back with only the new messages. Blocked while a trade with an unverified exchange code is active.`}
          confirmLabel="Delete for me"
          cancelLabel="Keep Chat"
          variant="danger"
          isLoading={isDeletingConversation}
        />
      )}

      {/* Layer 5 Modals */}
      {selectedConversation && activeTransaction && (
        <>
          <ConfirmModal
            isOpen={isNoShowConfirmOpen}
            onClose={() => setIsNoShowConfirmOpen(false)}
            onConfirm={handleReportNoShow}
            title="Report a no-show"
            message={`Report that ${partnerName} didn't turn up? The trade closes and it counts against their profile. Only report if you were at the meetup and they never came.`}
            confirmLabel="Report No-Show"
            cancelLabel="Back"
            variant="danger"
            isLoading={isReportingNoShow}
          />

          <VerifyExchangeModal
            isOpen={isVerifyModalOpen}
            onClose={() => setIsVerifyModalOpen(false)}
            transactionId={activeTransaction.id}
            partnerName={partnerName}
            onSuccess={(updatedTransaction) => {
              setActiveTransaction(updatedTransaction);
              fetchMessages(selectedConversation.id, false);
            }}
          />

          <ReviewModal
            isOpen={isReviewModalOpen}
            onClose={() => setIsReviewModalOpen(false)}
            transactionId={activeTransaction.id}
            partnerName={partnerName}
            onSuccess={() => {
              fetchTransactionContext();
            }}
          />

          <ConfirmModal
            isOpen={isCancelConfirmOpen}
            onClose={() => setIsCancelConfirmOpen(false)}
            onConfirm={handleCancelTrade}
            title="Cancel Trade"
            message="Cancel this trade? This can't be undone."
            confirmLabel="Cancel Trade"
            cancelLabel="Keep Trade"
            variant="danger"
            isLoading={isCancellingTrade}
          />
        </>
      )}
    </div>
  );
}

export default function MessagesPage() {
  return (
    <Suspense fallback={
      <div className="min-h-[60vh] flex items-center justify-center">
        <Loader2 className="w-10 h-10 animate-spin text-primary" />
      </div>
    }>
      <MessagesContent />
    </Suspense>
  );
}
