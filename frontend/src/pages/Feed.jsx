import { useEffect, useState } from "react";
import { api } from "../api";
import { Card, ErrorNote, Field, Modal, Page, useAction } from "../ui";

const KIND = {
  birthday: { emoji: "🎂", label: "Birthday" }, anniversary: { emoji: "🏆", label: "Work anniversary" },
  new_joiner: { emoji: "👋", label: "New joiner" }, holiday: { emoji: "🪔", label: "Holiday" },
  announcement: { emoji: "📣", label: "Announcement" },
};
const EMO = { like: "👍", celebrate: "🎉", love: "❤️" };

/** Company feed as employees see it in the app + HR tools: post announcements, pin, delete, moderate comments.
 *  Birthday / anniversary / new-joiner / holiday posts are created automatically every morning. */
export default function Feed() {
  const run = useAction();
  const [items, setItems] = useState([]);
  const [upcoming, setUpcoming] = useState([]);
  const [next, setNext] = useState(null);
  const [error, setError] = useState(null);
  const [f, setF] = useState({ title: "", body: "", pinned: false });
  const [comments, setComments] = useState(null);

  const load = async (before) => {
    try {
      const r = await api.get("/api/feed", { limit: 20, before });
      setItems((prev) => (before ? [...prev, ...r.items] : r.items));
      if (!before) setUpcoming(r.upcoming || []);
      setNext(r.next_before);
      setError(null);
    } catch (e) { setError(e.message); }
  };
  useEffect(() => { load(); }, []);

  const openComments = async (post) => setComments({ post, rows: await api.get(`/api/feed/${post.id}/comments`) });

  return (
    <Page title="Feed & Announcements">
      <div className="cal-layout">
        <div className="page">
          <Card title="Post an announcement">
            <Field label="Title"><input value={f.title} maxLength={160} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="e.g. Office closed on Monday for maintenance" /></Field>
            <Field label="Message"><textarea rows={4} value={f.body} maxLength={4000} onChange={(e) => setF({ ...f, body: e.target.value })} style={{ width: "100%" }} /></Field>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <label className="row"><input type="checkbox" checked={f.pinned} onChange={(e) => setF({ ...f, pinned: e.target.checked })} /> Pin to the top</label>
              <button className="btn primary" disabled={f.title.trim().length < 3} onClick={async () => {
                if (await run(() => api.post("/api/feed", f), "Posted to everyone")) { setF({ title: "", body: "", pinned: false }); load(); }
              }}>Post</button>
            </div>
          </Card>
          <ErrorNote error={error} />
          {items.map((p) => {
            const k = KIND[p.kind] || KIND.announcement;
            const total = Object.values(p.reactions || {}).reduce((a, b) => a + b, 0);
            return (
              <Card key={p.id}>
                <div className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
                  <span className="muted">{k.emoji} {k.label} · {new Date(p.created_at).toLocaleString()}{p.author ? ` · by ${p.author}` : ""}</span>
                  <span className="row">
                    {p.pinned && <span className="badge warn">pinned</span>}
                    <button className="btn small" onClick={() => run(async () => { await api.patch(`/api/feed/${p.id}`, { pinned: !p.pinned }); load(); }, p.pinned ? "Unpinned" : "Pinned")}>{p.pinned ? "Unpin" : "Pin"}</button>
                    <button className="btn small danger" onClick={() => {
                      if (window.confirm("Delete this post for everyone?")) run(async () => { await api.del(`/api/feed/${p.id}`); load(); }, "Post deleted");
                    }}>Delete</button>
                  </span>
                </div>
                <h3>{p.title}</h3>
                {p.staff && <div className="muted">{p.staff.name}{p.staff.designation ? ` · ${p.staff.designation}` : ""}</div>}
                {p.body && <p style={{ whiteSpace: "pre-wrap" }}>{p.body}</p>}
                <div className="row muted">
                  <span>{Object.entries(p.reactions || {}).map(([r, n]) => `${EMO[r] || r} ${n}`).join("  ") || "No reactions"}</span>
                  <button className="btn small ghost" onClick={() => openComments(p)}>{p.comment_count} comment{p.comment_count === 1 ? "" : "s"}</button>
                  {total > 0 && <span>· {total} reaction{total === 1 ? "" : "s"}</span>}
                </div>
              </Card>
            );
          })}
          {next && <button className="btn" onClick={() => load(next)}>Load older posts</button>}
        </div>
        <Card title="Coming up (next 14 days)">
          {upcoming.length === 0 ? <div className="empty">No birthdays or anniversaries coming up</div> : upcoming.map((u, i) => (
            <div key={i} className="hol-row">
              <div className={`hol-date ${u.kind === "birthday" ? "festival" : "national"}`}><b>{u.in_days}</b><span>{u.in_days === 1 ? "day" : "days"}</span></div>
              <div><b>{u.staff.name}</b><div className="muted">{u.kind === "birthday" ? "🎂 Birthday" : `🏆 ${u.years} year anniversary`} · {u.date}</div></div>
            </div>
          ))}
          <p className="muted" style={{ marginTop: 8 }}>Posts for birthdays, work anniversaries, new joiners and holidays appear automatically each morning. Birthdays use the staff field “Date of birth”, anniversaries “Joining date”.</p>
        </Card>
      </div>
      {comments && (
        <Modal title={`Comments · ${comments.post.title}`} onClose={() => setComments(null)}>
          {comments.rows.length === 0 ? <div className="empty">No comments</div> : comments.rows.map((c) => (
            <div key={c.id} className="hol-row">
              <div style={{ flex: 1 }}><b>{c.name}</b> <span className="muted">{new Date(c.created_at).toLocaleString()}</span><div>{c.text}</div></div>
              <button className="btn small danger" onClick={() => run(async () => {
                await api.del(`/api/feed/comments/${c.id}`);
                setComments({ ...comments, rows: comments.rows.filter((x) => x.id !== c.id) });
                load();
              }, "Comment removed")}>Remove</button>
            </div>
          ))}
        </Modal>
      )}
    </Page>
  );
}
