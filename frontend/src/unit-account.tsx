import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, ApiError } from "./api";
import { useAuth } from "./auth";
import { LessonAudio, LessonAudioRow } from "./lesson-audio";
import type { LessonPosition } from "./lesson-stages";
import type { LearningUnit, PathKind } from "./learning-paths";
import type { ChoiceResult } from "./presentation-types";
import type { Health } from "./types";

interface PositionState {
  position: LessonPosition | null;
  version: number;
}

interface UnitAccount extends PositionState {
  learned: string[];
  total: number;
  score: { correct: number; attempts: number };
  history: (ChoiceResult & {
    submission_id: string;
    prompt: string;
    selected: string;
  })[];
  next_offset: number | null;
}

export function usePathAccount(kind: PathKind, slug = "") {
  const owner = useAuth().session?.user.id;
  return useQuery({
    queryKey: ["path-account", owner, kind, slug],
    queryFn: ({ signal }) =>
      api<{
        units: Record<string, { total: number; learned: number }>;
        resume_unit_key: string | null;
      }>(`/me/paths/${kind}/${encodeURIComponent(slug)}`, {
        ownerId: owner,
        signal,
      }),
    enabled: !!owner && !!slug,
    retry: false,
  });
}

export function useUnitAccount(kind: PathKind, slug = "", unitKey = "") {
  const auth = useAuth();
  const owner = auth.session?.user.id;
  const key = ["unit-account", owner, kind, slug, unitKey] as const;
  const path = `/me/paths/${kind}/${encodeURIComponent(slug)}/units/${encodeURIComponent(unitKey)}`;
  const progress = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => api<UnitAccount>(path, { signal, ownerId: owner }),
    enabled: !!owner && !!slug && !!unitKey,
    retry: false,
  });
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => api<Health>("/health", { anonymous: true }),
    enabled: !!owner,
  });
  return {
    ...progress,
    key,
    path,
    owner,
    writable: !!owner && !!health.data?.account_writes_enabled,
    waiting:
      (!!owner && (progress.isPending || health.isPending)) ||
      (auth.configured && !auth.ready),
  };
}

type Account = ReturnType<typeof useUnitAccount>;

type PendingPosition = { value: LessonPosition; version: number };

function pendingPosition(key: string): PendingPosition | null {
  try {
    const entry = JSON.parse(
      localStorage.getItem(key) || "null",
    ) as PendingPosition | null;
    if (
      entry &&
      Number.isSafeInteger(entry.version) &&
      entry.version >= 0 &&
      ["guided", "full"].includes(entry.value?.mode) &&
      typeof entry.value.stage === "string" &&
      Array.isArray(entry.value.visited) &&
      entry.value.visited.every((id) => typeof id === "string")
    )
      return entry;
  } catch {
    // The server position is still available if browser storage is unavailable.
  }
  return null;
}

function positionKey(position: LessonPosition | null | undefined) {
  return JSON.stringify(
    position
      ? [
          position.mode,
          position.stage,
          position.card ?? null,
          position.item ?? null,
          [...position.visited].sort(),
        ]
      : null,
  );
}

export function useUnitResume(account: Account) {
  const cache = useQueryClient();
  const storageKey = account.owner
    ? `kanji-connection:position:${account.owner}:${account.path}`
    : "";
  const [pending, setPending] = useState(() =>
    storageKey ? pendingPosition(storageKey) : null,
  );
  const pendingRef = useRef(pending);
  const [failure, setFailure] = useState<Error>();
  const initialized = useRef(false);
  const latest = useRef(account);
  latest.current = account;
  const store = useCallback(
    (entry: PendingPosition | null) => {
      const previous = pendingRef.current;
      pendingRef.current = entry;
      setPending(entry);
      if (!storageKey) return;
      try {
        if (entry) localStorage.setItem(storageKey, JSON.stringify(entry));
        else if (
          JSON.stringify(pendingPosition(storageKey)) ===
          JSON.stringify(previous)
        )
          localStorage.removeItem(storageKey);
      } catch {
        // The current page can still save directly while it is open.
      }
    },
    [storageKey],
  );
  const capture = useCallback(
    (value: LessonPosition) => {
      if (!initialized.current) {
        initialized.current = true;
        return;
      }
      const current = latest.current;
      if (!current.writable || !current.data) return;
      const buffered = pendingRef.current;
      if (
        positionKey(value) ===
        positionKey(buffered?.value ?? current.data.position)
      )
        return;
      store({ value, version: buffered?.version ?? current.data.version });
    },
    [store],
  );
  const mutation = useMutation({
    mutationFn: ({ value, version }: PendingPosition) =>
      api<PositionState>(`${account.path}/position`, {
        ownerId: account.owner,
        method: "PUT",
        body: JSON.stringify({ position: value, expected_version: version }),
      }),
    onSuccess: (result, submitted) => {
      setFailure(undefined);
      cache.setQueryData<UnitAccount>(account.key, (old) =>
        old ? { ...old, ...result } : old,
      );
      const buffered = pendingRef.current;
      if (buffered)
        store(
          positionKey(buffered.value) === positionKey(submitted.value)
            ? null
            : { ...buffered, version: result.version },
        );
      void cache.invalidateQueries({
        queryKey: ["path-account", account.owner],
      });
    },
    onError: setFailure,
  });
  const { mutate, isPending } = mutation;
  useEffect(() => {
    if (!account.writable || !account.data || !pending || isPending || failure)
      return;
    const timer = window.setTimeout(() => mutate(pending), 400);
    return () => window.clearTimeout(timer);
  }, [account.writable, account.data, pending, isPending, failure, mutate]);
  useEffect(() => {
    if (!(failure instanceof ApiError) || failure.status !== 0) return;
    const retryOnConnection = () => setFailure(undefined);
    window.addEventListener("online", retryOnConnection);
    return () => window.removeEventListener("online", retryOnConnection);
  }, [failure]);
  async function retry() {
    if (!pending) return;
    const refreshed = await account.refetch();
    if (refreshed.data) {
      const latest = { ...pending, version: refreshed.data.version };
      store(latest);
      mutate(latest);
    }
  }
  return {
    capture,
    failure: failure?.message,
    saving: isPending,
    retry,
    initialPosition: pending?.value ?? account.data?.position ?? null,
  };
}

export function UnitProgressPanel({
  account,
  unit,
}: {
  account: Account;
  unit: LearningUnit;
}) {
  const cache = useQueryClient();
  const [filter, setFilter] = useState<"all" | "known" | "pending">("all");
  const [offset, setOffset] = useState(0);
  const data = account.data;
  const older = useQuery({
    queryKey: [...account.key, "history", offset],
    queryFn: ({ signal }) =>
      api<UnitAccount>(`${account.path}?offset=${offset}`, {
        ownerId: account.owner,
        signal,
      }),
    enabled: !!account.owner && offset > 0,
  });
  const marker = useMutation({
    mutationFn: ({
      target,
      id,
      learned,
    }: {
      target: string;
      id: number;
      learned: boolean;
    }) =>
      api(`${account.path}/learned/${target}/${id}`, {
        ownerId: account.owner,
        method: "PUT",
        body: JSON.stringify({ learned }),
      }),
    onSuccess: () => {
      void cache.invalidateQueries({
        queryKey: ["unit-account", account.owner],
      });
      void cache.invalidateQueries({
        queryKey: ["path-account", account.owner],
      });
    },
  });
  if (!account.owner)
    return (
      <p className="subtle">
        <Link to="/account">เข้าสู่ระบบ</Link> เพื่อบันทึกผลฝึกและความคืบหน้า
      </p>
    );
  if (!data)
    return (
      account.error && (
        <p role="alert">
          เปิดข้อมูลในบัญชีไม่ได้{" "}
          <button type="button" onClick={() => void account.refetch()}>
            ลองใหม่
          </button>
        </p>
      )
    );
  const known = new Set(data.learned);
  const rows = unit.items.filter(
    (item) =>
      item.type !== "sentence" &&
      (filter === "all" ||
        known.has(`${item.type}:${item.id}`) === (filter === "known")),
  );
  const history = offset ? older.data : data;
  return (
    <section className="notice content-stack" aria-label="ความคืบหน้าในหน่วย">
      <h2>ความคืบหน้าของคุณ</h2>
      <p>
        เรียนแล้ว {known.size} จาก {data.total} รายการ · ตอบถูก{" "}
        {data.score.correct} จาก {data.score.attempts} ครั้ง
      </p>
      {!account.writable && (
        <p className="subtle">บัญชีเปิดดูความคืบหน้าได้ในโหมดอ่านอย่างเดียว</p>
      )}
      <details>
        <summary>ทบทวนและทำเครื่องหมายสิ่งที่เรียน</summary>
        <label>
          แสดง{" "}
          <select
            value={filter}
            onChange={(event) => {
              const value = event.target.value;
              if (value === "all" || value === "known" || value === "pending")
                setFilter(value);
            }}
          >
            <option value="all">ทั้งหมด</option>
            <option value="known">เรียนแล้ว</option>
            <option value="pending">ยังไม่ได้ทำเครื่องหมาย</option>
          </select>
        </label>
        {marker.error && <p role="alert">{marker.error.message}</p>}
        <LessonAudio
          enabled
          exactOnly
          includeExpansion
          playbackScope={account.path}
        >
          <ul className="content-stack">
            {rows.map((item) => {
              const key = `${item.type}:${item.id}`;
              const learned = known.has(key);
              const reading =
                item.type === "kanji"
                  ? (item.kanji.onyomi[0] ?? item.kanji.kunyomi[0])
                  : item.reading;
              return (
                <li className="vocabulary-item" key={key}>
                  <details>
                    <summary>
                      <span lang="ja">{item.text}</span>
                    </summary>
                    <LessonAudioRow
                      clip={
                        reading
                          ? {
                              kind: item.type === "kanji" ? "kanji" : "word",
                              text: item.text,
                              reading,
                            }
                          : undefined
                      }
                    >
                      {reading && <span lang="ja">{reading}</span>}
                    </LessonAudioRow>
                    <p>{item.meaning_th || item.context_note_th}</p>
                  </details>
                  <button
                    type="button"
                    aria-pressed={learned}
                    disabled={!account.writable || marker.isPending}
                    onClick={() =>
                      marker.mutate({
                        target: item.type,
                        id: item.id,
                        learned: !learned,
                      })
                    }
                  >
                    {learned
                      ? "ทำเครื่องหมายว่ายังต้องทบทวน"
                      : "ทำเครื่องหมายว่าเรียนแล้ว"}
                  </button>
                </li>
              );
            })}
          </ul>
        </LessonAudio>
      </details>
      <details>
        <summary>ประวัติและคำอธิบายแบบฝึก</summary>
        {older.isFetching && <p role="status">กำลังโหลดประวัติ</p>}
        {older.error && (
          <button type="button" onClick={() => void older.refetch()}>
            ลองโหลดอีกครั้ง
          </button>
        )}
        {history?.history.length === 0 && <p>ยังไม่มีคำตอบที่บันทึก</p>}
        <ul className="content-stack">
          {history?.history.map((item) => (
            <li key={item.submission_id}>
              <strong>{item.prompt}</strong>
              <p>
                {item.correct ? "ตอบถูก" : "ตอบผิด"} ·{" "}
                <span lang="ja">{item.selected}</span>
              </p>
              <p>{item.explanation}</p>
            </li>
          ))}
        </ul>
        {offset > 0 && (
          <button
            type="button"
            onClick={() => setOffset(Math.max(0, offset - 20))}
          >
            ย้อนหลังหนึ่งหน้า
          </button>
        )}
        {history && history.next_offset !== null && (
          <button
            type="button"
            onClick={() => setOffset(history.next_offset ?? 0)}
          >
            คำตอบก่อนหน้านี้
          </button>
        )}
      </details>
    </section>
  );
}
