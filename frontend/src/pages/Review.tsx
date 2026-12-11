import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RotateCcw } from "lucide-react";
import { api } from "../api";
import {
  DataState,
  LoadingState,
  ReadOnlyNotice,
  PrivateNotice,
  AccountGate,
} from "../components";
import { Link, useSearchParams } from "react-router-dom";
import type { Health } from "../types";
import { useAuth } from "../auth";
import type { CloudReview } from "../learning-types";
import { KanjiReadingContexts, KanjiReadingList, LessonAudio, LessonAudioRow, useStopAudioOnChange } from "../lesson-audio";
interface Card {
  character: string;
  meaning_th: string;
  kunyomi: string[];
  onyomi: string[];
  schedule?: CloudReview | null;
  private_development?: boolean;
  vocabulary_id?: number | null;
  reading?: string | null;
}
const cardKey = (card: Card) => card.vocabulary_id ? `word:${card.vocabulary_id}` : card.character;

export default function Review() {
  const { session, ready } = useAuth();
  const [params] = useSearchParams();
  const filter = params.get("jlpt");
  const level = filter === "1" || filter === "2" || filter === "3" || filter === "4" ? filter : null;
  if (!ready)
    return (
      <div className="page section">
        <LoadingState>กำลังตรวจบัญชี…</LoadingState>
      </div>
    );
  if (!session)
    return (
      <AccountGate
        title="แฟลชการ์ดในจังหวะของคุณ"
        description="เข้าสู่ระบบเพื่อดูคิวทบทวนและผลการจำส่วนตัว ข้อมูลนี้จะผูกกับบัญชีของคุณเท่านั้น"
      />
    );
  const review = <PersonalReview key={`${session.user.id}:${level}`} level={level} />;
  return level ? (
    <LessonAudio enabled exactOnly includeExpansion slug={`jlpt:n${level}`} playbackScope={`review-n${level}`}>
      {review}
    </LessonAudio>
  ) : review;
}
function PersonalReview({ level }: { level: "1" | "2" | "3" | "4" | null }) {
  const { session, ready } = useAuth();
  const cache = useQueryClient();
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => api<Health>("/health", { anonymous: true }),
  });
  const cloud = !!session && health.data?.content_mode === "database";
  const readOnly = !cloud || health.data?.account_writes_enabled !== true;
  const key = ["review-cards", session?.user.id, cloud, level];
  const { data, isPending, error, refetch } = useQuery({
    queryKey: key,
    queryFn: () => level && !cloud
      ? Promise.resolve([])
      : api<Card[]>(level ? `/me/jlpt/${level}/review-cards` : cloud ? "/me/review-cards" : "/kanjis"),
    enabled: ready && !!health.data,
  });
  const [queue, setQueue] = useState<string[] | null>(null);
  const [revealed, setRevealed] = useState(false);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [kind, setKind] = useState("all");
  const cards = data?.filter((card) => kind === "all" || (kind === "word") === !!card.vocabulary_id);
  const due =
    cards?.filter((k) => {
      const s = k.schedule;
      return !s || Date.parse(s.due) <= Date.now();
    }) || [];
  const chars = queue ?? due.map(cardKey);
  const card = cards?.find((k) => cardKey(k) === chars[0]);
  useStopAudioOnChange(`${chars[0]}:${revealed}`);
  async function answer(knew: boolean) {
    if (!card || busy || readOnly) return;
    setBusy(true);
    setMessage("");
    try {
      if (cloud) {
        const result = await api<CloudReview>(
          card.vocabulary_id ? `/me/jlpt/${level}/vocabulary-reviews/${card.vocabulary_id}`
            : `/me/reviews/${encodeURIComponent(card.character)}`,
          {
            ownerId: session?.user.id,
            method: "PUT",
            body: JSON.stringify({
              knew,
              expected_version: card.schedule?.version || 0,
            }),
          },
        );
        cache.setQueryData<Card[]>(key, (old) =>
          old?.map((k) =>
            cardKey(k) === cardKey(card) ? { ...k, schedule: result } : k,
          ),
        );
        void cache.invalidateQueries({ queryKey: ["dashboard"] });
      }
      setQueue(knew ? chars.slice(1) : [...chars.slice(1), cardKey(card)]);
      setRevealed(false);
    } catch (e) {
      setMessage((e as Error).message);
      void refetch();
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="page section review-page">
      <p className="eyebrow">A LITTLE EVERY DAY</p>
      <h1>{level ? `ทบทวน JLPT N${level}` : "ให้ความทรงจำค่อย ๆ เติบโต"}</h1>
      <p className="lead">
        {cloud
          ? "แฟลชการ์ดส่วนตัว · เซิร์ฟเวอร์คำนวณกำหนดทบทวน"
          : "ตัวอย่างบัตรคำ · ยังไม่พร้อมบันทึกกับบัญชี"}
      </p>
      {level && <Link to={`/jlpt/n${level}`} className="text-link">กลับไปยัง JLPT N{level}</Link>}
      {level && data && (
        <label className="form-field path-field">
          <span>ชนิดแฟลชการ์ด</span>
          <select value={kind} disabled={busy} onChange={(event) => {
            setKind(event.target.value);
            setQueue(null);
            setRevealed(false);
          }}>
            <option value="all">ทั้งหมด</option>
            <option value="kanji">คันจิ</option>
            <option value="word">คำศัพท์</option>
          </select>
        </label>
      )}
      <DataState
        loading={isPending || health.isPending}
        error={error || health.error}
        retry={() => {
          void refetch();
          void health.refetch();
        }}
      />
      {readOnly && <ReadOnlyNotice />}
      {data?.some((k) => k.private_development) && <PrivateNotice />}
      {message && (
        <p role="alert" className="notice">
          {message}
        </p>
      )}
      {card ? (
        <>
          <p className="subtle">เหลือในรอบนี้ {chars.length} {level ? "รายการ" : "ตัว"}</p>
          <button
            className="flashcard"
            disabled={busy}
            onClick={() => setRevealed((v) => !v)}
            aria-label={revealed ? "ซ่อนคำตอบ" : "เปิดคำตอบ"}
            aria-expanded={revealed}
          >
            <span lang="ja">{card.character}</span>
            {revealed ? (
              <div>
                <h2>{card.meaning_th}</h2>
                {card.private_development && <p lang="ja">
                  {card.kunyomi.join("・")} / {card.onyomi.join("・")}
                </p>}
              </div>
            ) : (
              <p>แตะเพื่อเปิดคำตอบ</p>
            )}
          </button>
          {revealed && !card.private_development && card.reading && (
            <LessonAudioRow clip={{ kind: "word", text: card.character, reading: card.reading }}>
              <span lang="ja">{card.reading}</span>
            </LessonAudioRow>
          )}
          {revealed && !card.private_development && !card.vocabulary_id && (
            <dl className="review-audio-readings">
              <dt>คุนโยมิ</dt><dd><KanjiReadingList character={card.character} readings={card.kunyomi} /></dd>
              <dt>อนโยมิ</dt><dd><KanjiReadingList character={card.character} readings={card.onyomi} /></dd>
            </dl>
          )}
          {revealed && level && !card.vocabulary_id && <KanjiReadingContexts character={card.character} />}
          {revealed && (
            <div className="review-actions">
              <button
                disabled={busy || readOnly}
                onClick={() => void answer(false)}
              >
                ยังจำไม่ได้ · ลองอีกครั้ง
              </button>
              <button
                className="primary"
                disabled={busy || readOnly}
                onClick={() => void answer(true)}
              >
                จำได้แล้ว ✓
              </button>
            </div>
          )}
        </>
      ) : (
        cards &&
        !error && (
          <div className="notice content-stack">
            {cards.length === 0 ? (
              <>
                <h2>{level ? "ยังไม่มีบัตรที่เปิดให้เข้าถึง" : "ยังไม่มีบัตรคันจิที่เปิดให้เข้าถึง"}</h2>
                <Link className="text-link" to="/lessons">
                  ดูบทเรียนและสิทธิ์ของบัญชี
                </Link>
              </>
            ) : (
              <>
                <h2>ยังไม่มีการ์ดที่ถึงกำหนด 🌱</h2>
                <p>กลับมาทบทวนอีกครั้งตามกำหนด หรือฝึกชุดนี้ซ้ำได้</p>
                <div className="action-group">
                  <button
                    onClick={() => {
                      setQueue(cards.map(cardKey));
                      setRevealed(false);
                    }}
                  >
                    <RotateCcw size={16} /> ฝึกอีกครั้ง
                  </button>
                </div>
              </>
            )}
          </div>
        )
      )}
      <p className="subtle">
        จำได้: นัดครั้งแรก 1 วัน แล้วเพิ่มเป็นสองเท่า สูงสุด 90 วัน
        <br />
        จำไม่ได้: ลองซ้ำในรอบนี้ และนัดใหม่ใน 1 วัน · ประเมินความจำด้วยตนเอง
      </p>
    </div>
  );
}
