import { useQuery } from "@tanstack/react-query";
import { Square, Volume2 } from "lucide-react";
import { audioIndexPaths } from "./audio-index-paths";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

export type LessonAudioKind =
  "kanji" | "component" | "word" | "sentence" | "term" | "quiz_choice";
export const JAPANESE_AUDIO_ATTRIBUTION = "VOICEVOX:四国めたん";
const bucket = "kanji-japanese-audio";
const { lessons: indexPath, n5: expansionIndexPath, n4: n4IndexPath, n3: n3IndexPath, n2: n2IndexPath, n1: n1IndexPath } =
  audioIndexPaths;
const timeoutMs = 12_000;

interface PlaybackIndex {
  version: number;
  bucket: string;
  attribution: string;
  lessons: Record<string, Record<string, string>>;
  shared: Record<string, string>;
  files: Record<string, string>;
  contexts?: Record<string, { text: string; reading: string; level?: number; meaning_th?: string }[]>;
  reading_contexts?: Record<string, Record<string, { text: string; reading: string }>>;
  note_audio?: Record<string, { text: string; reading: string }>;
  local_preview?: true;
}

async function getIndex(
  path: (typeof audioIndexPaths)[keyof typeof audioIndexPaths] = indexPath,
) {
  const response = await fetch(path);
  const html = response.headers.get("content-type")?.includes("text/html");
  if (path !== indexPath && (response.status === 404 || html)) return null;
  if (
    !response.ok ||
    html
  )
    throw new Error("Japanese audio index is unavailable");
  const index = (await response.json()) as PlaybackIndex;
  if (
    index.version !== 2 ||
    index.bucket !== bucket ||
    index.attribution !== JAPANESE_AUDIO_ATTRIBUTION ||
    !index.shared ||
    !index.lessons ||
    !index.files
  )
    throw new Error("Invalid Japanese audio index");
  return index;
}

const lookupCache = new Map<string, Promise<string>>();

export function audioLookupKey(
  kind: LessonAudioKind,
  text: string,
  reading: string,
) {
  const key = [kind, text.trim(), normalizeReading(reading)].join("\x1f");
  const pending = lookupCache.get(key);
  if (pending) return pending;
  const digest = crypto.subtle.digest("SHA-256", new TextEncoder().encode(key))
    .then((hash) => Array.from(new Uint8Array(hash).slice(0, 16), (value) =>
      value.toString(16).padStart(2, "0")).join(""))
    .catch((error: unknown) => {
      lookupCache.delete(key);
      throw error;
    });
  if (lookupCache.size >= 4096) lookupCache.clear();
  lookupCache.set(key, digest);
  return digest;
}

function normalizeReading(reading: string) {
  return reading
    .trim()
    .normalize("NFC")
    .replace(/[ァ-ヶ]/g, (character) =>
      String.fromCharCode(character.charCodeAt(0) - 0x60),
    )
    .replaceAll(".", "");
}

type PlaybackState = {
  control: string;
  phase: "loading" | "playing" | "error";
} | null;
interface AudioContextValue {
  index: PlaybackIndex;
  expansion?: PlaybackIndex;
  n4?: PlaybackIndex;
  n3?: PlaybackIndex;
  n2?: PlaybackIndex;
  n1?: PlaybackIndex;
  slug?: string;
  quizOnly: boolean;
  exactOnly: boolean;
  origin: string;
  state: PlaybackState;
  toggle: (control: string, url: string) => void;
  stop: () => void;
}
const LessonAudioContext = createContext<AudioContextValue | null>(null);

export function useLessonAudioAvailable() {
  return useContext(LessonAudioContext) !== null;
}

export function LessonAudio({
  slug,
  enabled,
  quizOnly = false,
  exactOnly = false,
  includeExpansion = false,
  playbackScope,
  children,
}: {
  slug?: string;
  enabled: boolean;
  quizOnly?: boolean;
  exactOnly?: boolean;
  includeExpansion?: boolean;
  playbackScope: string;
  children: ReactNode;
}) {
  const origin = (import.meta.env.VITE_SUPABASE_URL || "").replace(/\/$/, "");
  const active = enabled && /^https:\/\/[a-z0-9]+\.supabase\.co$/.test(origin);
  const includeN1 = includeExpansion && (!slug || slug === "jlpt:n1");
  const index = useQuery({
    queryKey: ["japanese-lesson-audio-index"],
    queryFn: () => getIndex(),
    enabled: active,
    staleTime: Infinity,
    retry: false,
  });
  const expansion = useQuery({
    queryKey: ["japanese-n5-audio-index"],
    queryFn: () => getIndex(expansionIndexPath),
    enabled: active && includeExpansion,
    staleTime: Infinity,
    retry: false,
  });
  const n4 = useQuery({
    queryKey: ["japanese-n4-audio-index"],
    queryFn: () => getIndex(n4IndexPath),
    enabled: active && includeExpansion,
    staleTime: Infinity,
    retry: false,
  });
  const n3 = useQuery({
    queryKey: ["japanese-n3-audio-index"],
    queryFn: () => getIndex(n3IndexPath),
    enabled: active && includeExpansion,
    staleTime: Infinity,
    retry: false,
  });
  const n2 = useQuery({
    queryKey: ["japanese-n2-audio-index"],
    queryFn: () => getIndex(n2IndexPath),
    enabled: active && includeExpansion,
    staleTime: Infinity,
    retry: false,
  });
  const n1 = useQuery({
    queryKey: ["japanese-n1-audio-index"],
    queryFn: () => getIndex(n1IndexPath),
    enabled: active && includeN1,
    staleTime: Infinity,
    retry: false,
  });
  const current = useRef<{
    element: HTMLAudioElement;
    control: string;
    timer?: number;
  } | null>(null);
  const [state, setState] = useState<PlaybackState>(null);

  const release = useCallback(() => {
    const session = current.current;
    current.current = null;
    if (!session) return;
    window.clearTimeout(session.timer);
    const audio = session.element;
    audio.onended = audio.onerror = audio.onwaiting = audio.onplaying = null;
    audio.pause();
    audio.removeAttribute("src");
    audio.load();
  }, []);

  const stop = useCallback(() => {
    release();
    setState(null);
  }, [release]);

  useLayoutEffect(() => {
    setState(null);
    return release;
  }, [active, playbackScope, release, slug, quizOnly]);

  function toggle(control: string, url: string) {
    const sameControl = current.current?.control === control;
    release();
    if (sameControl) {
      setState(null);
      return;
    }
    const audio = new Audio(url);
    const session = {
      element: audio,
      control,
      timer: undefined as number | undefined,
    };
    current.current = session;
    const finish = (error: boolean) => {
      if (current.current !== session) return;
      release();
      setState(error ? { control, phase: "error" } : null);
    };
    function loading() {
      if (current.current !== session) return;
      window.clearTimeout(session.timer);
      session.timer = window.setTimeout(() => finish(true), timeoutMs);
      setState({ control, phase: "loading" });
    }
    audio.onwaiting = loading;
    audio.onplaying = () => {
      if (current.current !== session) return;
      window.clearTimeout(session.timer);
      setState({ control, phase: "playing" });
    };
    audio.onended = () => finish(false);
    audio.onerror = () => finish(true);
    loading();
    audio.play().catch(() => finish(true));
  }

  const value =
    active && index.data
      ? {
          index: index.data,
          expansion: includeExpansion ? expansion.data ?? undefined : undefined,
          n4: includeExpansion ? n4.data ?? undefined : undefined,
          n3: includeExpansion ? n3.data ?? undefined : undefined,
          n2: includeExpansion ? n2.data ?? undefined : undefined,
          n1: includeN1 ? n1.data ?? undefined : undefined,
          slug,
          quizOnly,
          exactOnly,
          origin,
          state,
          toggle,
          stop,
        }
      : null;
  return (
    <LessonAudioContext.Provider value={value}>
      {children}
      {active && (index.isError || (includeExpansion && (expansion.isError || n4.isError || n3.isError || n2.isError)) || (includeN1 && n1.isError)) && (
        <div className="lesson-audio-notice">
          เสียงภาษาญี่ปุ่นยังโหลดไม่ได้{" "}
          <button type="button" onClick={() => {
            if (index.isError) void index.refetch();
            if (includeExpansion && expansion.isError) void expansion.refetch();
            if (includeExpansion && n4.isError) void n4.refetch();
            if (includeExpansion && n3.isError) void n3.refetch();
            if (includeExpansion && n2.isError) void n2.refetch();
            if (includeN1 && n1.isError) void n1.refetch();
          }}>
            ลองใหม่
          </button>
        </div>
      )}
    </LessonAudioContext.Provider>
  );
}

export interface LessonAudioClip {
  kind: LessonAudioKind;
  text: string;
  reading?: string;
  slug?: string;
  quiz?: boolean;
  fallbackKind?: LessonAudioKind;
  hideUnavailable?: boolean;
}

function scopedAudioIndex(context: AudioContextValue | null, lesson: string | undefined) {
  if (lesson === "jlpt:n1") return context?.n1;
  if (lesson === "jlpt:n2") return context?.n2;
  if (lesson === "jlpt:n3") return context?.n3;
  if (lesson === "jlpt:n4") return context?.n4;
  if (lesson === "jlpt:n5") return context?.expansion;
}

export function LessonAudioRow({
  clip,
  children,
  as: Tag = "span",
  showText = false,
}: {
  clip?: LessonAudioClip;
  children?: ReactNode;
  as?: "span" | "div";
  showText?: boolean;
}) {
  const {
    kind,
    text = "",
    reading,
    slug,
    quiz,
    fallbackKind,
    hideUnavailable,
  } = clip || {};
  const context = useContext(LessonAudioContext);
  const control = useId();
  const allowed =
    !!context &&
    (!context.quizOnly || quiz) &&
    (!context.exactOnly || kind !== "term");
  const kana = reading || (kind === "term" ? "" : undefined);
  const lesson = slug || context?.slug;
  const levelIndex = scopedAudioIndex(context, lesson);
  const readingExample = kind === "kanji" && reading
    ? [levelIndex, context?.expansion, context?.n4, context?.n3, context?.n2, context?.n1]
      .map(index => index?.reading_contexts?.[text]?.[reading.trim().normalize("NFC")])
      .find(Boolean)
    : undefined;
  const exampleText = readingExample?.text;
  const exampleReading = readingExample?.reading;
  const [resolved, setResolved] = useState<{
    lookup: string;
    keys: string[];
    exampleKey?: string;
  }>();
  const lookup = JSON.stringify([kind, fallbackKind, text, kana, exampleText, exampleReading]);
  useEffect(() => {
    if (!allowed || !kind || kana === undefined || !globalThis.crypto?.subtle)
      return;
    let cancelled = false;
    void Promise.all([
      Promise.all((fallbackKind ? [kind, fallbackKind] : [kind]).map((type) =>
        audioLookupKey(type, text, kana))),
      exampleText && exampleReading ? audioLookupKey("word", exampleText, exampleReading) : undefined,
    ])
      .then(([keys, exampleKey]) => {
        if (!cancelled) setResolved({ lookup, keys, exampleKey });
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [allowed, exampleReading, exampleText, fallbackKind, kind, lookup, kana, text]);
  const resolvedLookup = resolved?.lookup === lookup ? resolved : undefined;
  function resolveLegacyClip(key: string) {
    if (!context) return;
    const scoped = lesson ? context.index.lessons[lesson]?.[key] : undefined;
    if (scoped === "") return;
    const path = context.index.files[scoped ?? context.index.shared[key]];
    if (path) return { path, previewPrefix: undefined };
  }
  function resolveExpansionClip(key: string) {
    if (!context || (lesson && context.index.lessons[lesson]?.[key] === "")) return;
    for (const [level, index] of [
      ["n5", context.expansion], ["n4", context.n4], ["n3", context.n3], ["n2", context.n2], ["n1", context.n1],
    ] as const) {
      const file = index?.files[index.shared[key]];
      if (file) return {
        path: file,
        previewPrefix: import.meta.env.DEV && index?.local_preview ? `/__${level}_audio/` : undefined,
      };
    }
  }
  const direct = resolvedLookup?.keys.map(resolveLegacyClip).find(Boolean)
    ?? resolvedLookup?.keys.map(resolveExpansionClip).find(Boolean);
  const contextual = !direct && resolvedLookup?.exampleKey
    ? resolveLegacyClip(resolvedLookup.exampleKey) ?? resolveExpansionClip(resolvedLookup.exampleKey)
    : undefined;
  const selected = direct ?? contextual;
  const path = selected?.path;
  const ready =
    context &&
    allowed &&
    resolvedLookup &&
    path &&
    /^ja\/metan-normal\/wav-[a-f0-9]{24}\/[a-f0-9]{64}\.mp3$/.test(path);
  const unavailable =
    context &&
    allowed &&
    resolvedLookup &&
    !ready &&
    !hideUnavailable &&
    kind !== "term" &&
    kind !== "quiz_choice";
  if (children == null && !ready) return null;
  const state =
    context?.state?.control === control ? context.state.phase : null;
  const busy = state === "loading" || state === "playing";
  const label = contextual ? `${exampleText} (${exampleReading})`
    : !reading || text === reading ? text : `${text} (${reading})`;
  return (
    <Tag className="lesson-audio-row">
      <Tag className="lesson-audio-copy">
        {children}
        {showText && ready && <span lang="ja">{text}</span>}
        {contextual && ready && <small className="reading-audio-context">
          ในคำว่า <span lang="ja">{exampleText}（{exampleReading}）</span>
        </small>}
      </Tag>
      {ready && (
        <button
          type="button"
          className="lesson-audio-button"
          data-active={busy || undefined}
          aria-label={`${busy ? "หยุดเสียง" : state === "error" ? "ลองฟังอีกครั้ง" : "ฟังเสียง"} ${label}`}
          onClick={() =>
            context.toggle(
              control,
              selected?.previewPrefix
                ? `${selected.previewPrefix}${path}`
                : `${context.origin}/storage/v1/object/public/${bucket}/${path}`,
            )
          }
        >
          {busy ? (
            <Square size={16} aria-hidden="true" />
          ) : (
            <Volume2 size={16} aria-hidden="true" />
          )}
        </button>
      )}
      {unavailable && (
        <small className="audio-unavailable">
          {kind === "kanji" ? "ยังไม่มีเสียงสำหรับคำอ่านนี้" : "ยังไม่มีเสียง"}
        </small>
      )}
      {ready && (
        <span
          role="status"
          className={state === "error" ? "lesson-audio-error" : "sr-only"}
        >
          {state === "loading"
            ? "กำลังโหลดเสียง…"
            : state === "error"
              ? "เล่นเสียงไม่ได้ กรุณาลองอีกครั้ง"
              : ""}
        </span>
      )}
    </Tag>
  );
}

export function KanjiReadingContexts({ character }: { character: string }) {
  const context = useContext(LessonAudioContext);
  const scoped = scopedAudioIndex(context, context?.slug);
  const words = scoped?.contexts?.[character]?.length ? scoped.contexts[character]
    : context?.expansion?.contexts?.[character] ?? context?.n4?.contexts?.[character]
      ?? context?.n3?.contexts?.[character] ?? context?.n2?.contexts?.[character] ?? context?.n1?.contexts?.[character];
  if (!words?.length) return null;
  return <details className="reading-contexts">
    <summary>ฟังคำอ่านในคำศัพท์</summary>
    {words.map(({ text, reading, level, meaning_th }) => (
      <LessonAudioRow key={`${text}:${reading}`} clip={{ kind: "word", text, reading }}>
        <span lang="ja">{text}（{reading}）</span>
        {meaning_th && <span> · {meaning_th}</span>}
        {level && (level === 5 || (level === 4 && context?.slug === "jlpt:n3")
          || (level > 2 && context?.slug === "jlpt:n2")
          || (level > 1 && context?.slug === "jlpt:n1")) && (
          <span className="count-label">พื้นฐาน N{level}</span>
        )}
      </LessonAudioRow>
    ))}
  </details>;
}

export function useStopAudioOnChange(scope: string | number | undefined) {
  const stop = useContext(LessonAudioContext)?.stop;
  useLayoutEffect(() => stop, [scope, stop]);
}

export function AudioText({
  text,
  slug,
  quiz,
}: {
  text: string;
  slug?: string;
  quiz?: boolean;
}) {
  const context = useContext(LessonAudioContext);
  if (!context || (context.quizOnly && !quiz)) return text;
  if (context.exactOnly) {
    const notes = scopedAudioIndex(context, context.slug)?.note_audio;
    if (!notes) return text;
    // A parenthesized reading is part of the key, so homographs can coexist.
    const parts = text.matchAll(/([\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}々ー]+(?:（[ぁ-ゖァ-ヺー]+）)?)/gu);
    const examples = [...new Set(Array.from(parts, ([mention]) => mention))]
      .filter((mention) => Object.hasOwn(notes, mention));
    if (!examples.length) return text;
    return <>
      {text}
      {examples.map((mention) => (
        <LessonAudioRow key={mention} clip={{ kind: "word", ...notes[mention], quiz }}>
          <span lang="ja">{mention}</span>
        </LessonAudioRow>
      ))}
    </>;
  }
  const segments = text.split(
    /([\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}々ー]+[。！？]?)/u,
  );
  const terms = [
    ...new Set(
      segments.filter(
        (part, index) => index % 2 && !/^\p{Script=Han}$/u.test(part),
      ),
    ),
  ];
  if (terms.length === 1 && text === terms[0]) {
    return (
      <LessonAudioRow clip={{ kind: "term", text, slug, quiz }}>
        <span lang="ja">{text}</span>
      </LessonAudioRow>
    );
  }
  return (
    <>
      {segments.map((part, index) =>
        index % 2 ? (
          <span lang="ja" key={index}>
            {part}
          </span>
        ) : (
          part
        ),
      )}
      {terms.map((term) => (
        <LessonAudioRow
          key={term}
          clip={{ kind: "term", text: term, slug, quiz }}
          showText
        />
      ))}
    </>
  );
}

export function KanjiReadingList({
  character,
  readings,
}: {
  character: string;
  readings: string[];
}) {
  return readings.length
    ? [...new Set(readings)].map((reading) => (
        <LessonAudioRow
          key={reading}
          clip={{ kind: "kanji", text: character, reading }}
        >
          <span lang="ja">{reading}</span>
        </LessonAudioRow>
      ))
    : "—";
}

export function KanjiAudioReadings({
  character,
  onyomi,
  kunyomi,
  primary,
}: {
  character: string;
  onyomi: string[];
  kunyomi: string[];
  primary?: string;
}) {
  const available = useContext(LessonAudioContext);
  if (!available) return null;
  const rows = [
    ["音読み", onyomi],
    ["訓読み", kunyomi],
  ] as const;
  const groups = rows
    .map(([label, values]) => ({
      label,
      values: [...new Set(values)].filter(
        (value) =>
          !primary || normalizeReading(value) !== normalizeReading(primary),
      ),
    }))
    .filter((group) => group.values.length);
  if (!groups.length) return null;
  return (
    <details className="kanji-audio-readings">
      <summary>คำอ่านเพิ่มเติม</summary>
      <dl>
        {groups.map(({ label, values }) => (
          <div key={label}>
            <dt lang="ja">{label}</dt>
            <dd>
              <KanjiReadingList character={character} readings={values} />
            </dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
