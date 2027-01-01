// 지도 이름표 끝에 붙이는 탈출 조건 꼬리표 — 누르지 않아도 조건이 보이게, 짧게.
// 조건 글 전체는 탈출구를 눌렀을 때 나온다(RadarMap exRulesText).
type Rules = { closed?: boolean; untar?: boolean; late_min?: number | string; late?: boolean; solo?: boolean | "unsure"; skill?: { name: string; level: number }; unsure?: boolean; gear?: string; pay?: { cur: string; amount: number }; need?: { name: string; n: number } };
type Ex = { switch?: boolean; sw?: { kind: string }[]; rules?: Rules };
type Strings = { [k: string]: string };

const SW_KEY: Record<string, string> = { power: "radarSwPower", button: "radarSwButton", console: "radarSwConsole", urinal: "radarSwUrinal", pump: "radarSwPump" };
const CUR: Record<string, string> = { EUR: "€", USD: "$", RUB: "₽" };

/** 꼬리표 목록(앞쪽일수록 탈출에 먼저 필요한 것). max 를 넘으면 뒤를 자르고 … 를 붙인다. 조건이 없으면 빈 글. */
export function exTags(x: Ex, t: Strings, max = 4): string {
  const out: string[] = [];
  const r = x.rules ?? {};
  if (r.closed) out.push(t.exTagClosed);
  if (r.untar) out.push("UN");
  if (r.gear === "gps") out.push("GPS");
  else if (r.gear === "nopack") out.push(t.exTagNoPack);
  else if (r.gear === "climb") out.push(t.exTagClimb); // 파라코드 + Red Rebel 둘 다
  if (r.skill?.name) out.push(`${t[`exSkill${r.skill.name}`] ?? r.skill.name}${r.skill.level}`);
  if (r.solo) out.push(r.solo === "unsure" ? `${t.exTagSolo}?` : t.exTagSolo);
  if (typeof r.late_min === "number") out.push(t.exTagMin.replace("{n}", String(r.late_min)));
  else if (r.late || r.late_min) out.push(t.exTagTime);
  if (r.need?.name) out.push(/keycard/i.test(r.need.name) ? t.exTagCard : t.exTagItem);
  // 스위치: 눌러야 하는 것의 종류(같은 종류는 한 번). 순서를 모르는 탈출구는 번개 표시만
  const kinds = [...new Set((x.sw ?? []).map((w) => t[SW_KEY[w.kind] ?? "radarSwLever"]))];
  if (kinds.length) out.push(...kinds);
  else if (x.switch) out.push("⚡");
  if (r.pay?.amount) out.push(`${CUR[r.pay.cur] ?? ""}${r.pay.amount.toLocaleString("en-US")}`);
  if (!out.length) return "";
  const cut = out.length > max ? [...out.slice(0, max), "…"] : out;
  return ` (${cut.join("·")}${r.unsure ? "?" : ""})`;
}
