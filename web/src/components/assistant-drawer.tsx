"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Fragment, useEffect, useRef, useState } from "react";
import {
  ArrowUpRight,
  Check,
  ExternalLink,
  Loader2,
  MessageCircle,
  RotateCcw,
  Send,
  Sparkles,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { getChatStarter, sendChatMessage, setMyCareer, updateMe } from "@/lib/api";
import type { ChatAction, ChatMessage } from "@/lib/types";
import { cn } from "@/lib/utils";

const STORAGE_KEY = "studentos-assistant-history-v1";

function renderInlineBold(line: string) {
  const parts = line.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-foreground">
          {part.slice(2, -2)}
        </strong>
      );
    }
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

function FormattedText({ text }: { text: string }) {
  const blocks = text.split(/\n\n+/);
  return (
    <div className="space-y-2 text-sm leading-relaxed">
      {blocks.map((block, bIdx) => {
        const lines = block.split("\n").filter((l) => l.trim().length > 0);
        const isBullets = lines.length > 0 && lines.every((l) => /^[-*]\s+/.test(l.trim()));
        if (isBullets) {
          return (
            <ul key={bIdx} className="list-disc space-y-1 pl-4">
              {lines.map((line, lIdx) => (
                <li key={lIdx}>{renderInlineBold(line.trim().replace(/^[-*]\s+/, ""))}</li>
              ))}
            </ul>
          );
        }
        return (
          <p key={bIdx} className="whitespace-pre-line">
            {lines.map((line, lIdx) => (
              <Fragment key={lIdx}>
                {lIdx > 0 ? <br /> : null}
                {renderInlineBold(line)}
              </Fragment>
            ))}
          </p>
        );
      })}
    </div>
  );
}

export function AssistantDrawer() {
  const pathname = usePathname() || "/";
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [providerLabel, setProviderLabel] = useState("Built-in Advisor");
  const [suggestions, setSuggestions] = useState<string[]>([
    "I'm stuck here — what should I do next?",
    "What courses should I take next semester?",
    "Which career fits me best?",
    "Show me jobs for my path",
  ]);
  const [disclaimer, setDisclaimer] = useState(
    "Advising aid from your StudentOS profile and public catalog. Not official GVSU advising or SIS."
  );
  const [pendingConfirm, setPendingConfirm] = useState<string | null>(null);
  const [appliedActions, setAppliedActions] = useState<Record<string, boolean>>({});
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  // Restore conversation across page navigation.
  useEffect(() => {
    try {
      const saved = window.sessionStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved) as ChatMessage[];
        if (Array.isArray(parsed)) setMessages(parsed.slice(-30));
      }
    } catch {
      /* ignore storage issues */
    }
  }, []);

  useEffect(() => {
    try {
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(messages.slice(-30)));
    } catch {
      /* ignore storage issues */
    }
  }, [messages]);

  // Refresh page-aware starter prompts when opened or when navigating pages.
  useEffect(() => {
    if (!open) return;
    let active = true;
    getChatStarter(pathname)
      .then((res) => {
        if (!active) return;
        setProviderLabel(res.providerLabel || "Built-in Advisor");
        if (res.suggestions?.length) setSuggestions(res.suggestions);
        if (res.disclaimer) setDisclaimer(res.disclaimer);
      })
      .catch(() => {
        /* keep defaults */
      });
    return () => {
      active = false;
    };
  }, [open, pathname]);

  // Keep latest message in view.
  useEffect(() => {
    if (!open) return;
    const node = scrollRef.current;
    if (node) {
      node.scrollTop = node.scrollHeight;
    }
  }, [messages, open, sending]);

  // Close with Escape.
  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  async function submitText(raw: string) {
    const text = raw.trim();
    if (!text || sending) return;
    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      content: text,
    };
    const nextHistory = [...messages, userMsg];
    setMessages(nextHistory);
    setInput("");
    setSending(true);
    setPendingConfirm(null);

    try {
      const res = await sendChatMessage({
        message: text,
        currentPath: pathname,
        history: messages.slice(-10).map((m) => ({ role: m.role, content: m.content })),
      });
      setProviderLabel(res.providerLabel || providerLabel);
      if (res.suggestions?.length) setSuggestions(res.suggestions);
      if (res.disclaimer) setDisclaimer(res.disclaimer);
      const assistantMsg: ChatMessage = {
        id: `a-${Date.now()}`,
        role: "assistant",
        content: res.reply,
        providerLabel: res.providerLabel,
        fallbackNote: res.fallbackNote,
        links: res.links,
        actions: res.actions,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not reach StudentOS Assistant.";
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          content: `I ran into a problem answering that (${msg}). Try again in a moment.`,
        },
      ]);
    } finally {
      setSending(false);
      setTimeout(() => inputRef.current?.focus(), 20);
    }
  }

  async function runAction(action: ChatAction) {
    if (appliedActions[action.id] || busyAction) return;
    if (pendingConfirm !== action.id) {
      setPendingConfirm(action.id);
      return;
    }
    setBusyAction(action.id);
    try {
      if (action.type === "set_career" && action.payload.targetCareer) {
        await setMyCareer(action.payload.targetCareer);
        toast.success(`Target career updated.`);
      } else if (action.type === "set_program" && action.payload.programId) {
        await updateMe({
          programId: action.payload.programId as "cs-bs" | "applied-cs-ms",
        });
        toast.success(`Degree program updated.`);
      }
      setAppliedActions((prev) => ({ ...prev, [action.id]: true }));
      setPendingConfirm(null);
      router.refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not apply that change.");
    } finally {
      setBusyAction(null);
    }
  }

  function resetChat() {
    setMessages([]);
    setPendingConfirm(null);
    setAppliedActions({});
    try {
      window.sessionStorage.removeItem(STORAGE_KEY);
    } catch {
      /* ignore */
    }
  }

  return (
    <>
      {!open ? (
        <Button
          type="button"
          onClick={() => setOpen(true)}
          aria-label="Open StudentOS Assistant"
          className="fixed right-4 bottom-4 z-50 h-12 rounded-full px-4 shadow-lg ring-1 ring-black/10 md:right-6 md:bottom-6"
        >
          <Sparkles className="size-4" />
          <span>Ask StudentOS</span>
        </Button>
      ) : null}

      {open ? (
        <section
          role="dialog"
          aria-label="StudentOS Assistant"
          className="fixed right-3 bottom-3 z-50 flex h-[min(640px,calc(100dvh-2rem))] w-[min(430px,calc(100vw-1.5rem))] flex-col overflow-hidden rounded-2xl border border-border bg-background shadow-2xl md:right-6 md:bottom-6"
        >
          <header className="flex items-center justify-between gap-2 border-b bg-[color:var(--header)] px-4 py-3 text-[color:var(--header-foreground)]">
            <div className="flex min-w-0 items-center gap-2">
              <div className="flex size-8 shrink-0 items-center justify-center rounded-full bg-white/15">
                <MessageCircle className="size-4" />
              </div>
              <div className="min-w-0">
                <p className="truncate font-heading text-sm font-semibold leading-tight">
                  StudentOS Assistant
                </p>
                <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-white/75">
                  <span>{providerLabel}</span>
                  <span>·</span>
                  <span className="truncate">{pathname}</span>
                </div>
              </div>
            </div>
            <div className="flex items-center gap-1">
              {messages.length > 0 ? (
                <Button
                  type="button"
                  size="icon-sm"
                  variant="ghost"
                  title="Clear chat"
                  className="text-white/80 hover:bg-white/10 hover:text-white"
                  onClick={resetChat}
                >
                  <RotateCcw className="size-3.5" />
                </Button>
              ) : null}
              <Button
                type="button"
                size="icon-sm"
                variant="ghost"
                title="Close assistant"
                className="text-white/80 hover:bg-white/10 hover:text-white"
                onClick={() => setOpen(false)}
              >
                <X className="size-4" />
              </Button>
            </div>
          </header>

          <div ref={scrollRef} className="flex-1 space-y-4 overflow-y-auto px-4 py-4">
            {messages.length === 0 ? (
              <div className="space-y-4">
                <div className="rounded-xl border bg-muted/40 p-3.5 text-sm">
                  <p className="font-medium">How can I help right now?</p>
                  <p className="mt-1 text-muted-foreground">
                    Ask what courses to take next semester, whether Thesis or Master&apos;s Project
                    fits your timeline, which career matches your record, what jobs are open, or
                    what to do if you&apos;re stuck on this screen.
                  </p>
                </div>
                <div className="space-y-2">
                  <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                    Try asking
                  </p>
                  <div className="flex flex-col gap-1.5">
                    {suggestions.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => submitText(prompt)}
                        className="rounded-lg border bg-card px-3 py-2 text-left text-sm transition-colors hover:bg-muted"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              messages.map((msg) => (
                <div
                  key={msg.id}
                  className={cn(
                    "flex flex-col gap-2",
                    msg.role === "user" ? "items-end" : "items-start"
                  )}
                >
                  <div
                    className={cn(
                      "max-w-[90%] rounded-2xl px-3.5 py-2.5",
                      msg.role === "user"
                        ? "bg-primary text-primary-foreground"
                        : "border bg-card text-card-foreground"
                    )}
                  >
                    {msg.role === "user" ? (
                      <p className="whitespace-pre-wrap text-sm">{msg.content}</p>
                    ) : (
                      <FormattedText text={msg.content} />
                    )}
                    {msg.fallbackNote ? (
                      <p className="mt-2 text-[11px] text-muted-foreground">{msg.fallbackNote}</p>
                    ) : null}
                  </div>

                  {msg.role === "assistant" && msg.actions && msg.actions.length > 0 ? (
                    <div className="flex max-w-[95%] flex-wrap gap-1.5">
                      {msg.actions.map((action) => {
                        const done = Boolean(appliedActions[action.id]);
                        const confirming = pendingConfirm === action.id;
                        const isBusy = busyAction === action.id;
                        return (
                          <Button
                            key={action.id}
                            type="button"
                            size="xs"
                            variant={done ? "secondary" : confirming ? "default" : "outline"}
                            disabled={done || isBusy}
                            onClick={() => runAction(action)}
                            className="h-auto py-1 text-left whitespace-normal"
                          >
                            {done ? (
                              <>
                                <Check className="size-3 text-emerald-600" />
                                Applied: {action.label}
                              </>
                            ) : isBusy ? (
                              <>
                                <Loader2 className="size-3 animate-spin" />
                                Saving…
                              </>
                            ) : confirming ? (
                              <>Confirm: {action.label}?</>
                            ) : (
                              <>{action.label}</>
                            )}
                          </Button>
                        );
                      })}
                    </div>
                  ) : null}

                  {msg.role === "assistant" && msg.links && msg.links.length > 0 ? (
                    <div className="flex max-w-[95%] flex-wrap gap-1.5">
                      {msg.links.map((link) =>
                        link.external ? (
                          <a
                            key={link.href}
                            href={link.href}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 rounded-full border bg-muted/60 px-2.5 py-1 text-xs text-foreground transition-colors hover:bg-muted"
                          >
                            <span className="max-w-[230px] truncate">{link.label}</span>
                            <ExternalLink className="size-3 shrink-0" />
                          </a>
                        ) : (
                          <Link
                            key={link.href}
                            href={link.href}
                            className="inline-flex items-center gap-1 rounded-full border bg-muted/60 px-2.5 py-1 text-xs text-foreground transition-colors hover:bg-muted"
                          >
                            <span className="max-w-[230px] truncate">{link.label}</span>
                            <ArrowUpRight className="size-3 shrink-0" />
                          </Link>
                        )
                      )}
                    </div>
                  ) : null}
                </div>
              ))
            )}

            {sending ? (
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Loader2 className="size-3.5 animate-spin" />
                <span>Checking your profile, catalog, and job board…</span>
              </div>
            ) : null}
          </div>

          {messages.length > 0 && !sending ? (
            <div className="flex gap-1.5 overflow-x-auto border-t bg-muted/20 px-3 py-2">
              {suggestions.slice(0, 3).map((prompt) => (
                <Badge
                  key={prompt}
                  variant="outline"
                  className="cursor-pointer shrink-0 hover:bg-muted"
                  onClick={() => submitText(prompt)}
                >
                  {prompt}
                </Badge>
              ))}
            </div>
          ) : null}

          <form
            className="border-t bg-background p-3"
            onSubmit={(e) => {
              e.preventDefault();
              submitText(input);
            }}
          >
            <div className="flex items-end gap-2">
              <Textarea
                ref={inputRef}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    submitText(input);
                  }
                }}
                rows={1}
                placeholder="Ask about courses, careers, jobs, or this page…"
                className="min-h-[40px] max-h-28 resize-none text-sm"
                disabled={sending}
              />
              <Button
                type="submit"
                size="icon"
                disabled={sending || !input.trim()}
                aria-label="Send message"
                className="size-10 shrink-0"
              >
                <Send className="size-4" />
              </Button>
            </div>
            <p className="mt-2 text-[11px] leading-snug text-muted-foreground">{disclaimer}</p>
          </form>
        </section>
      ) : null}
    </>
  );
}
