import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { DeskChatSummary } from "../../types";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** `D Mon` in the browser's local time, e.g. `29 Nov`. */
const day = (iso: string): string => {
  const d = new Date(iso);
  return `${d.getDate()} ${MONTHS[d.getMonth()]}`;
};

/** The caller's desk chats beside the conversation. A failed list shows only the heading and `New chat`. */
export function DeskChatNav({ current }: { current?: string }) {
  const [chats, setChats] = useState<DeskChatSummary[] | null>(null);

  useEffect(() => {
    api.listDeskChats().then(setChats, () => setChats(null));
  }, []);

  return (
    <nav className="desk-chats" aria-label="Chats">
      <h2>{chats ? `Chats (${chats.length})` : "Chats"}</h2>
      <a className="desk-new-chat" href="#/argus/desk">New chat</a>
      {chats?.length === 0 && <p className="muted">No chats yet.</p>}
      <ul>
        {chats?.map((c) => (
          <li key={c.id}>
            <a href={`#/argus/desk/${c.id}`} aria-current={String(c.id) === current ? "page" : undefined}>
              <span>{c.title}</span>
              <span className="muted">{day(c.updated_at)}</span>
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}
