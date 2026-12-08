// 12-08 후원 창 '송금 메모용 코드' — 후원해 주신 분이 누구인지 송금 메모로 알아보기 위한 이 PC 의 짧은 코드.
// 설치 ID 에서 화면 안에서만 계산한다(서버 호출 없음). 설치 ID 자체는 보이지 않는다.
// 같은 설치 ID 면 언제나 같은 코드: sha256("tpo-code-v1|" + 소문자 ID) 앞 40비트 → 5비트씩 8글자(헷갈리는 I·L·O·U 뺀 32글자) → "ABCD-EFGH".
const ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

export async function donorCode(installId: string): Promise<string> {
  const data = new TextEncoder().encode("tpo-code-v1|" + installId.toLowerCase());
  const h = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
  let bits = 0n;
  for (let i = 0; i < 5; i++) bits = (bits << 8n) | BigInt(h[i]);
  let s = "";
  for (let i = 7; i >= 0; i--) s += ALPHABET[Number((bits >> BigInt(i * 5)) & 31n)];
  return s.slice(0, 4) + "-" + s.slice(4);
}
