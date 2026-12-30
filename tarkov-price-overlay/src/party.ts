// 지도 '파티 방' — 친구끼리 스크린샷 위치 공유. 중계 = Cloudflare Workers + Durable Objects.
// 게임 메모리는 읽지 않는다: 각자 게임에서 스크린샷을 찍을 때(radar.py 가 파일명 좌표를 읽은 순간) 그 위치만 방으로 보낸다.
// 웹소켓은 WebView 에서 바로 연다(사이드카·Rust 변경 없음). 프로토콜은 파티 서버 문서 참고.
import { useCallback, useEffect, useRef, useState } from "react";
import { partyIdentQuery, partyIdentReady, partyIdentShouldWait } from "./buildIdent";
import { cleanList, nextMessage, Q_MIN_MS, type QuestList } from "./partyQuests";

export const PARTY_URL = "wss://aquapado-party.aquapado.workers.dev"; // localStorage tarkov.party.url 로 바꿀 수 있다(로컬 시험용)
const K = {
  url: "tarkov.party.url",
  code: "tarkov.party.code",
  name: "tarkov.party.name",
  mid: "tarkov.party.mid",
  at: "tarkov.party.joinedAt", // 마지막으로 방에 있었던 시각 — 6시간 안이면 앱을 다시 켤 때 자동 재참가
  share: "tarkov.party.share",
  alias: "tarkov.party.alias", // 파티원 별명 {mid: 별명} — 내 화면에서만
  shareQ: "tarkov.party.shareQuests", // 내 진행 퀘스트 공유(같이 할 맵 추천) — "0" 이면 끔
  showQ: "tarkov.party.showQuests", // 파티원만 하는 퀘스트를 내 지도에도 — "0" 이면 끔
};
export const PARTY_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"; // 헷갈리는 0/O/1/I/L 제외(서버와 같은 집합)
const CODE_RE = /^[23456789ABCDEFGHJKMNPQRSTUVWXYZ]{6}$/;
const REJOIN_MS = 6 * 3600 * 1000;
const PING = '{"t":"ping"}'; // 서버가 글자 그대로 자동 응답(객체를 깨우지 않음)
// 60초마다 핑, 10초 안에 아무 메시지(퐁 포함)도 없으면 연결이 몰래 죽은 것으로 보고 바로 다시 접속.
// 답을 안 보면 공유기 등이 연결을 조용히 끊었을 때 위치가 죽은 연결로 사라진다.
// 시험용으로만 localStorage tarkov.party.pingMs 로 줄일 수 있다(2~60초).
const PING_MS = 60000;
const PONG_WAIT_MS = 10000;
// 재접속 상한 — 끝없이 다시 접속하면 파티 서버가 고장 난 날 Cloudflare Workers 하루 한도를 다 써서
// 통계·지도 자료까지 같이 멈출 수 있다.
// 간격은 5분까지 늘리고, 연속 10번 실패하면 멈춘 뒤 '다시 연결' 버튼을 보인다. '접속 받고 바로 끊기'가 되풀이돼도
// 간격이 0으로 돌아가지 않게, 연결이 1분 넘게 살아 있었을 때만 실패 횟수·간격을 되돌린다.
const MAX_FAILS = 10;
const RETRY_MAX_MS = 5 * 60 * 1000;
const STABLE_MS = 60 * 1000;
// 2시간 넘게 아무 활동(위치 보내기·받기·참가) 없이 있던 연결이 끊기면 다시 잇지 않는다(밤새 켜 둔 PC 의 재접속 반복 방지)
const IDLE_MS = 2 * 3600 * 1000;
// 서버(공지 응답 party_off)가 파티 방을 끌 수 있다 — App 이 공지를 읽고 setPartyRemoteOff 를 부른다
let remoteOff = false;
const offSubs = new Set<(off: boolean) => void>();
export function setPartyRemoteOff(v: boolean): void {
  if (v === remoteOff) return;
  remoteOff = v;
  offSubs.forEach((f) => f(v));
}

export type PartyStatus = "off" | "connecting" | "on" | "full" | "error" | "paused";
export type PartyPauseWhy = "fail" | "idle" | "server";
export type Friend = {
  mid: string;
  name: string; // 별명이 있으면 별명
  orig?: string; // 별명을 붙였을 때 서버가 준 원래 이름
  color: string;
  online: boolean;
  map?: string;
  x?: number;
  z?: number;
  yaw?: number; // 라디안
  at?: number; // 그 사람이 스크린샷을 찍은 시각(ms)
  rx?: number; // 내가 받은 시각(ms) — 반짝임용
};

// 방 코드는 예측하기 어려운 난수로(Math.random 대신). 32비트 값을 나눠 쓰므로 치우침은 무시할 만큼 작다.
const rand = (n: number) => {
  const a = new Uint32Array(n);
  crypto.getRandomValues(a);
  return Array.from(a, (v) => PARTY_ALPHABET[v % PARTY_ALPHABET.length]).join("");
};
// 받은 이름·색은 서버가 이미 다듬지만 앱에서도 한 번 더(서버가 바뀌거나 이상한 값이 와도 화면이 길게 늘거나 엉뚱한 색 값이 안 들어가게).
const safeName = (v: unknown) => [...String(v ?? "").replace(/[\u0000-\u001f\u007f]/g, "")].slice(0, 24).join("");
const safeColor = (v: unknown) => (typeof v === "string" && /^#[0-9a-fA-F]{3,8}$/.test(v) ? v : "#9aa0a6");
export const newPartyCode = () => rand(6);
export const normCode = (s: string) => s.toUpperCase().replace(/[^0-9A-Z]/g, "").slice(0, 6);
export const validCode = (s: string) => CODE_RE.test(s);
const get = (k: string) => {
  try {
    return localStorage.getItem(k);
  } catch {
    return null;
  }
};
const set = (k: string, v: string | null) => {
  try {
    if (v == null) localStorage.removeItem(k);
    else localStorage.setItem(k, v);
  } catch {}
};
function memberId(): string {
  let m = get(K.mid);
  if (!m || !/^[A-Za-z0-9_-]{4,40}$/.test(m)) {
    m = "m" + Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
    set(K.mid, m);
  }
  return m;
}
export function defaultPartyName(): string {
  return `Player-${memberId().slice(-4).toUpperCase()}`;
}

// prx = 다시 접속 시도 · prg = 재접속을 멈춤(상한·오래 쉼·서버 끔) · pqs = 내 퀘스트 목록을 보낸 횟수
type Opts = { onCount?: (key: "pc" | "pj" | "ps" | "pr" | "prx" | "prg" | "pqs") => void; onHello?: () => void };
/** 같이 할 맵 추천(사이드카 POST /radar/partyquests 응답) */
export type PartyRec = { maps: { id: string; name: string; shared: number; full: number; people: number; quests: string[] }[]; members: number };

export function useParty({ onCount, onHello }: Opts = {}) {
  const [code, setCode] = useState<string | null>(null);
  const [name, setNameState] = useState<string>(() => get(K.name) || "");
  const [share, setShareState] = useState<boolean>(() => get(K.share) !== "0");
  const [status, setStatus] = useState<PartyStatus>("off");
  const [me, setMe] = useState<{ mid: string; color: string } | null>(null);
  const [friends, setFriends] = useState<Friend[]>([]);
  const [pauseWhy, setPauseWhy] = useState<PartyPauseWhy | null>(null);
  const failRef = useRef(0); // 연속 실패(1분 넘게 산 연결이 나오면 0)
  const activeRef = useRef(Date.now()); // 마지막 활동 — 위치 보내기·받기·참가·다시 연결
  const wsRef = useRef<WebSocket | null>(null);
  const codeRef = useRef<string | null>(null);
  const retryRef = useRef(0);
  const timerRef = useRef<number>(0);
  const pingRef = useRef<number>(0);
  const pongRef = useRef<number>(0); // 핑을 보낸 뒤 답을 기다리는 타이머(무엇이든 받으면 지움)
  const cbRef = useRef({ onCount, onHello });
  cbRef.current = { onCount, onHello };
  const nameRef = useRef(name);
  nameRef.current = name;
  const connectedNameRef = useRef(""); // 지금 연결에 실어 보낸 이름 — 바뀌면 applyName 이 다시 접속
  // 파티원 별명(내 화면에서만): {mid: 별명}
  const [aliases, setAliases] = useState<Record<string, string>>(() => {
    try {
      const o = JSON.parse(get(K.alias) || "{}");
      return o && typeof o === "object" ? o : {};
    } catch {
      return {};
    }
  });

  // 진행 퀘스트 공유 → 같이 할 맵 추천. 서버는 넘기기만 하고 기억하지 않으므로: 들어갈 때(hello)·새 사람이 들어올 때(join)·
  // 내 목록이 바뀔 때만 보낸다(5.5초에 1개, 그 안에 또 바뀌면 최신 것만). 내 목록은 앱이 setMyQuests 로 넣어 준다(넣어 준 것이 없으면 null).
  const [shareQuests, setShareQuestsState] = useState<boolean>(() => get(K.shareQ) !== "0");
  const [showQuests, setShowQuestsState] = useState<boolean>(() => get(K.showQ) !== "0");
  const setShowQuests = useCallback((v: boolean) => {
    setShowQuestsState(v);
    set(K.showQ, v ? "1" : "0");
  }, []);
  const [friendQuests, setFriendQuests] = useState<Record<string, QuestList>>({});
  const [rec, setRec] = useState<PartyRec | null>(null);
  const [questsOn, setQuestsOn] = useState(false); // 앱이 내 목록을 넣어 주는 중(추가 기능 켜짐) — 패널에 공유 칸·추천을 보일지
  const myQRef = useRef<QuestList | null>(null);
  const shareQRef = useRef(shareQuests);
  shareQRef.current = shareQuests;
  const qSentRef = useRef(""); // 이 연결에 마지막으로 보낸 글자
  const qAtRef = useRef(0);
  const qTimerRef = useRef(0);
  const qForceRef = useRef(false);
  const pushQuests = useCallback((force = false) => {
    if (force) qForceRef.current = true;
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    const wait = qAtRef.current + Q_MIN_MS - Date.now();
    if (wait > 0) {
      if (!qTimerRef.current) qTimerRef.current = window.setTimeout(() => { qTimerRef.current = 0; pushQuests(); }, wait);
      return;
    }
    const msg = nextMessage(myQRef.current, shareQRef.current, qSentRef.current, qForceRef.current);
    qForceRef.current = false;
    if (!msg) return;
    try {
      ws.send(msg);
      qSentRef.current = msg;
      qAtRef.current = Date.now();
      cbRef.current.onCount?.("pqs");
    } catch {}
  }, []);
  const setMyQuests = useCallback((l: QuestList | null) => {
    myQRef.current = l ? cleanList(l) : null;
    setQuestsOn(!!l);
    pushQuests();
  }, [pushQuests]);
  const setShareQuests = useCallback((v: boolean) => {
    setShareQuestsState(v);
    shareQRef.current = v;
    set(K.shareQ, v ? "1" : "0");
    pushQuests();
  }, [pushQuests]);

  const stopSocket = () => {
    window.clearTimeout(timerRef.current);
    window.clearTimeout(qTimerRef.current);
    qTimerRef.current = 0;
    window.clearTimeout(pendTimerRef.current); // 모아 둔 위치는 옛 연결 몫 — 버린다
    pendTimerRef.current = 0;
    pendingRef.current = null;
    window.clearInterval(pingRef.current);
    window.clearTimeout(pongRef.current);
    pongRef.current = 0;
    const ws = wsRef.current;
    wsRef.current = null;
    if (ws) {
      ws.onclose = null;
      ws.onmessage = null;
      ws.onerror = null;
      try {
        ws.close(1000);
      } catch {}
    }
  };

  const connect = useCallback((c: string) => {
    stopSocket();
    codeRef.current = c;
    if (remoteOff) {
      setPauseWhy("server");
      setStatus("paused");
      return;
    }
    setPauseWhy(null);
    setStatus("connecting");
    // 공식 빌드 표식이 아직 비어 있으면(앱 켠 직후 자동 재참가) 표식 없이 들어가지 않고 잠깐(최대 6초) 기다린다 —
    // 서버는 표식 없는 입장을 옛 앱으로 보고 '가득 참'을 보내 방 코드가 지워진다
    if (partyIdentShouldWait()) {
      void partyIdentReady(6000).then(() => {
        if (codeRef.current === c && !wsRef.current) connect(c);
      });
      return;
    }
    const base = (get(K.url) || PARTY_URL).replace(/\/$/, "");
    const nm = (nameRef.current || "").trim() || defaultPartyName();
    connectedNameRef.current = nm;
    let ws: WebSocket;
    try {
      // 공식 빌드 확인 표식(buildIdent.ts — App 이 시작 때·30분마다 채움). 아직 비어 있으면 없이 들어간다
      ws = new WebSocket(`${base}/room/${c}?name=${encodeURIComponent(nm)}&mid=${encodeURIComponent(memberId())}${partyIdentQuery()}`);
    } catch {
      setStatus("error");
      return;
    }
    wsRef.current = ws;
    let full = false;
    let openedAt = 0;
    // 연결을 잃었을 때(닫힘·퐁 없음) — 2·4·8…최대 30초 간격으로 다시 접속(방 코드는 그대로)
    const lost = () => {
      window.clearInterval(pingRef.current);
      window.clearTimeout(pongRef.current);
      pongRef.current = 0;
      if (wsRef.current !== ws) return;
      wsRef.current = null;
      if (full || codeRef.current !== c) {
        if (full) {
          codeRef.current = null;
          setCode(null);
          set(K.code, null);
        }
        return;
      }
      if (openedAt && Date.now() - openedAt > STABLE_MS) {
        failRef.current = 0; // 한동안 잘 붙어 있던 연결 — 처음부터 다시 센다
        retryRef.current = 0;
      }
      failRef.current += 1;
      const why: PartyPauseWhy | null = remoteOff
        ? "server"
        : failRef.current >= MAX_FAILS
          ? "fail"
          : Date.now() - activeRef.current > IDLE_MS
            ? "idle"
            : null;
      if (why) {
        setPauseWhy(why);
        setStatus("paused");
        cbRef.current.onCount?.("prg");
        return;
      }
      setStatus("connecting");
      const wait = Math.min(RETRY_MAX_MS, 2000 * 2 ** retryRef.current);
      retryRef.current = Math.min(retryRef.current + 1, 8);
      cbRef.current.onCount?.("prx");
      timerRef.current = window.setTimeout(() => {
        if (codeRef.current === c) connect(c);
      }, wait);
    };
    ws.onopen = () => {
      openedAt = Date.now(); // 간격·실패 횟수는 1분 넘게 살아 있을 때 lost() 에서 되돌린다
      window.clearInterval(pingRef.current);
      const every = Math.max(2000, Math.min(PING_MS, Number(get("tarkov.party.pingMs")) || PING_MS));
      pingRef.current = window.setInterval(() => {
        try {
          ws.send(PING);
        } catch {}
        if (!pongRef.current)
          pongRef.current = window.setTimeout(() => {
            pongRef.current = 0;
            if (wsRef.current !== ws) return;
            // 답이 없다 = 몰래 끊긴 연결. 닫기 인사를 기다리지 않고 버린 뒤 다시 접속
            ws.onclose = null;
            ws.onmessage = null;
            try {
              ws.close(4003, "no pong");
            } catch {}
            lost();
          }, PONG_WAIT_MS);
      }, every);
    };
    ws.onmessage = (e) => {
      // 무엇이든 받으면 연결이 살아 있다는 뜻 — 퐁 대기 해제
      window.clearTimeout(pongRef.current);
      pongRef.current = 0;
      let d: any;
      try {
        d = JSON.parse(String(e.data));
      } catch {
        return;
      }
      if (!d || typeof d !== "object") return;
      if (d.t === "hello") {
        setStatus("on");
        setMe(d.you ?? null);
        set(K.at, String(Date.now()));
        setFriends(
          (Array.isArray(d.members) ? d.members : []).map((m: any) => ({
            mid: String(m.mid),
            name: safeName(m.name),
            color: safeColor(m.color),
            online: true,
            // 마지막 위치도 'pos' 와 같은 검사(숫자·유한·맵 이름 글자) — NaN·글자가 지도에 들어가지 않게
            ...(m.last && [m.last.x, m.last.z, m.last.yaw, m.last.at].every((v: unknown) => typeof v === "number" && Number.isFinite(v)) && typeof m.last.map === "string"
              ? { map: m.last.map, x: m.last.x, z: m.last.z, yaw: m.last.yaw, at: m.last.at }
              : {}),
          })),
        );
        cbRef.current.onHello?.();
        setFriendQuests({});
        qSentRef.current = ""; // 새 연결 — 서버는 아무것도 기억하지 않으니 처음부터
        qAtRef.current = 0;
        pushQuests(true);
      } else if (d.t === "q") {
        const l = cleanList(d);
        if (l && typeof d.mid === "string") setFriendQuests((Q) => ({ ...Q, [String(d.mid)]: l }));
      } else if (d.t === "join") {
        pushQuests(true); // 새로 들어온 사람은 내 목록을 모른다 — 한 번 다시 보낸다
        setFriends((F) => [...F.filter((f) => f.mid !== d.mid), { mid: String(d.mid), name: safeName(d.name), color: safeColor(d.color), online: true, ...(F.find((f) => f.mid === d.mid) ? pickPos(F.find((f) => f.mid === d.mid)!) : {}) }]);
      } else if (d.t === "leave") {
        setFriends((F) => F.map((f) => (f.mid === d.mid ? { ...f, online: false } : f)));
        setFriendQuests((Q) => {
          if (!(String(d.mid) in Q)) return Q;
          const n = { ...Q };
          delete n[String(d.mid)];
          return n;
        });
      } else if (d.t === "pos") {
        if (![d.x, d.z, d.yaw, d.at].every((v) => typeof v === "number" && Number.isFinite(v)) || typeof d.map !== "string") return;
        cbRef.current.onCount?.("pr");
        activeRef.current = Date.now();
        set(K.at, String(Date.now()));
        setFriends((F) => {
          const rest = F.filter((f) => f.mid !== d.mid);
          return [...rest, { mid: String(d.mid), name: safeName(d.name), color: safeColor(d.color), online: true, map: d.map, x: d.x, z: d.z, yaw: d.yaw, at: d.at, rx: Date.now() }];
        });
      } else if (d.t === "full") {
        full = true;
        setStatus("full");
      }
    };
    ws.onclose = lost;
    ws.onerror = () => {};
  }, []);

  const join = useCallback(
    (raw: string, created = false) => {
      const c = normCode(raw);
      if (!validCode(c)) return false;
      setCode(c);
      set(K.code, c);
      set(K.at, String(Date.now()));
      setFriends([]);
      cbRef.current.onCount?.(created ? "pc" : "pj");
      retryRef.current = 0;
      failRef.current = 0;
      activeRef.current = Date.now();
      connect(c);
      return true;
    },
    [connect],
  );
  const create = useCallback(() => join(newPartyCode(), true), [join]);
  const leave = useCallback(() => {
    codeRef.current = null;
    stopSocket();
    setCode(null);
    setStatus("off");
    setPauseWhy(null);
    setMe(null);
    setFriends([]);
    setFriendQuests({});
    setRec(null);
    set(K.code, null);
    set(K.at, null);
  }, []);

  /** 새 스크린샷 위치 — 방에 있고 공유가 켜져 있을 때만. yaw = 라디안 */
  // 서버는 멤버당 위치를 초당 1개만 받고 1초 안의 두 번째는 버린다 — 그 두 번째가 '더 새 위치'라 그대로 보내면
  // 친구에게 옛 위치가 남는다. 1.1초 안이면 모아 두었다가 최신 것만 보낸다.
  const lastSentRef = useRef(0);
  const pendingRef = useRef<string | null>(null);
  const pendTimerRef = useRef(0);
  const flush = useCallback(() => {
    pendTimerRef.current = 0;
    const ws = wsRef.current;
    const msg = pendingRef.current;
    pendingRef.current = null;
    if (!msg || !ws || ws.readyState !== WebSocket.OPEN) return;
    try {
      ws.send(msg);
      lastSentRef.current = Date.now();
      activeRef.current = lastSentRef.current;
      cbRef.current.onCount?.("ps");
    } catch {}
  }, []);
  const sendPos = useCallback(
    (map: string, x: number, z: number, yaw: number, at: number) => {
      const ws = wsRef.current;
      if (!ws || ws.readyState !== WebSocket.OPEN || !share) return false;
      if (![x, z, yaw, at].every(Number.isFinite) || !map) return false;
      pendingRef.current = JSON.stringify({ t: "pos", map: map.slice(0, 40), x: Math.round(x * 100) / 100, z: Math.round(z * 100) / 100, yaw: Math.round(yaw * 1000) / 1000, at: Math.round(at) });
      const wait = lastSentRef.current + 1100 - Date.now();
      if (wait <= 0) flush();
      else if (!pendTimerRef.current) pendTimerRef.current = window.setTimeout(flush, wait);
      return true;
    },
    [share, flush],
  );

  const setName = useCallback((v: string) => {
    const t = [...v.replace(/[\u0000-\u001f\u007f]/g, "")].slice(0, 16).join("");
    setNameState(t);
    set(K.name, t);
  }, []);
  // 방에 있는 동안 내 이름을 바꾸면 — 이름은 접속할 때만 서버로 가므로 같은 방에 다시 접속한다. 서버가 같은 mid 로
  // 'join' 을 다시 알리고 친구 앱은 그 mid 의 이름만 바꾼다(위치는 pickPos 로 유지). 이름 칸 Enter·칸을 벗어날 때 부른다.
  const applyName = useCallback(() => {
    const c = codeRef.current;
    const nm = (nameRef.current || "").trim() || defaultPartyName();
    if (c && nm !== connectedNameRef.current) {
      retryRef.current = 0;
      connect(c);
    }
  }, [connect]);
  // 멈춘 뒤 '다시 연결' 버튼 — 처음부터 다시 센다(서버가 꺼 둔 동안은 connect 가 다시 멈춤)
  const resume = useCallback(() => {
    const c = codeRef.current;
    if (!c) return;
    failRef.current = 0;
    retryRef.current = 0;
    activeRef.current = Date.now();
    connect(c);
  }, [connect]);
  // 서버가 파티를 끄면 지금 연결도 끊는다
  useEffect(() => {
    const f = (off: boolean) => {
      if (!off || !codeRef.current) return;
      stopSocket();
      setPauseWhy("server");
      setStatus("paused");
    };
    offSubs.add(f);
    return () => {
      offSubs.delete(f);
    };
  }, []);
  const setAlias = useCallback((mid: string, v: string) => {
    const t = [...v.replace(/[\u0000-\u001f\u007f]/g, "")].slice(0, 16).join("").trim();
    setAliases((A) => {
      const n = { ...A };
      if (t) n[mid] = t;
      else delete n[mid];
      set(K.alias, JSON.stringify(n));
      return n;
    });
  }, []);
  const setShare = useCallback((v: boolean) => {
    setShareState(v);
    set(K.share, v ? "1" : "0");
  }, []);

  // 앱을 다시 켤 때: 6시간 안에 있던 방이면 자동 재참가
  useEffect(() => {
    const c = get(K.code);
    const at = Number(get(K.at) || 0);
    if (c && validCode(c) && Date.now() - at < REJOIN_MS) {
      setCode(c);
      connect(c);
    } else if (c) {
      set(K.code, null);
    }
    return () => {
      codeRef.current = null;
      stopSocket();
    };
  }, [connect]);

  // 남이 보낸 mid 가 "__proto__" 같은 이름이면 aliases[mid] 가 객체를 집어 화면이 죽는다 — 내가 적어 둔 글자일 때만 쓴다
  const aliasOf = (mid: string) => (Object.prototype.hasOwnProperty.call(aliases, mid) && typeof aliases[mid] === "string" ? aliases[mid] : "");
  const shown = friends.map((f) => (aliasOf(f.mid) ? { ...f, name: aliasOf(f.mid), orig: f.name } : f));
  return { code, name, setName, applyName, share, setShare, status, pauseWhy, resume, me, friends: shown, setAlias, create, join, leave, sendPos,
    shareQuests, setShareQuests, showQuests, setShowQuests, friendQuests, setMyQuests, questsOn, rec, setRec };
}

function pickPos(f: Friend): Partial<Friend> {
  return f.map != null ? { map: f.map, x: f.x, z: f.z, yaw: f.yaw, at: f.at } : {};
}
