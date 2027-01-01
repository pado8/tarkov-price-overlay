<p align="center">🇬🇧 <b><a href="#english">English</a></b> &nbsp;·&nbsp; 🇰🇷 <a href="#korean">한국어</a> &nbsp;·&nbsp; 🇷🇺 <a href="https://tarkov.aquapado.com/ru">Русский</a> &nbsp;|&nbsp; 🌐 <a href="https://tarkov.aquapado.com/en">Official site (EN)</a> / <a href="https://tarkov.aquapado.com">공식 사이트 (KO)</a></p>
<a id="korean"></a>

# Tarkov Price Overlay

> **타르코프에서 마우스 올리고 F2** — 플리 시세 · 상인가 · 바터 · 제작 · 퀘스트 정보를 게임 위에 바로 띄워주는 **오픈소스 무료** Windows 오버레이 앱

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Open Source](https://img.shields.io/badge/Open-Source-brightgreen)](https://github.com/pado8/tarkov-price-overlay)
[![Built on tarkov.dev](https://img.shields.io/badge/Built%20on-tarkov.dev-c8aa64)](https://tarkov.dev)

> 🌐 **공식 사이트: [tarkov.aquapado.com](https://tarkov.aquapado.com)** — 다운로드·사용법·자주 묻는 질문·[탈콥 가이드(카파템·열쇠·퀘스트)](https://tarkov.aquapado.com/guide/)·[서비스 상태](https://tarkov.aquapado.com/status/)는 공식 사이트에서 확인하세요. 이 페이지는 소스 코드와 개발 기록입니다.

**[⬇ 최신 버전 다운로드](https://github.com/pado8/tarkov-price-overlay-releases/releases/latest)** · 한국어 / [English](#english)

> ⚠️ **공식 다운로드는 위 링크 한 곳뿐입니다.**
> 다른 곳에서 다운받지 마세요 — 코드는 [`pado8/tarkov-price-overlay`](https://github.com/pado8/tarkov-price-overlay)에서 공개되어 있으며, 빌드 결과물은 위 Releases 페이지에서만 배포합니다.

---

## 📸 실사용 화면

인벤토리에서는 아이템에 마우스를 올려 이름 툴팁이 뜨면, 레이드 바닥에서는 아이템을 바라보면 바로 F2 한 번 → 약 1초 만에 카드가 뜹니다.

![메인 시세 검색 화면](assets/screenshots/01-main-lookup.png)

플리 현재가 · 24h 범위 · 직전 거래가 · 상인 최고가 · 바터(양방향) · 하이드아웃 제작 · **퀘스트 필요 여부**까지 한 카드에. 무게 효율(₽/kg)·칸당 가격(₽/슬롯)도 자동 계산.

---

## ✨ 이런 분께

- 매번 알트탭으로 타르코프 위키나 가격 사이트 켜기 귀찮은 분
- 레이드 중 줍는 아이템이 팔만한 건지 즉석에서 판단하고 싶은 분
- 하이드아웃 / 퀘스트에 쓰이는 아이템인지 미리 알고 챙기고 싶은 분
- 바터·제작 재료 가치까지 한눈에 보고 싶은 분

---

## 🚀 기능 한눈에

| 기능 | 설명 |
|---|---|
| **F2 한 번에** | 마우스 올린 위치 캡처 → OCR → 가격 정보 표시 (1초 내외) |
| **🗺️ 지도** | 게임 스크린샷 키 한 번 → 내 위치 기준 탈출구·트랜짓·퀘스트 목표·보스 구역·스토리 목표의 방향·거리. '나란히 보기'로 시세 카드 + 전체 지도 (게임 메모리는 읽지 않음) |
| **플리 마켓** | 현재가 · 24h 범위 · 직전 거래가 · 칸당 가격 (₽/slot) |
| **상인 정보** | 최고가 상인 · 구매처 · 필요 상인 레벨 |
| **바터** | 이 아이템으로 얻는 바터 / 이 아이템이 재료인 바터 (양방향) |
| **하이드아웃 제작** | 재료로 사용되는 제작 레시피 |
| **하이드아웃 업그레이드** | 어떤 시설 Lv N 업그레이드에 이 아이템이 몇 개 필요한지 |
| **탄약 매트릭스** | 무기/탄약 캡처 시 같은 구경 탄 전체를 관통력·피해량·AC1-6으로 비교 |
| **루팅 등급** | ₽/칸 + 카파/퀘스트 가중치로 S/A/B/C/D 자동 등급 표시 |
| **땅바닥 캡처** | 인벤 호버 외에 레이드 중 땅에 떨어진 아이템도 자동 fallback 캡처 |
| **퀘스트** | 필요 퀘스트 · 수량 · FiR(인레이드) 여부 · 본인 진행 상황 자동 동기화 |
| **검색 기록** | 최근 15개 자동 저장, 클릭 한 번으로 재조회 |
| **PVP / PVE** | 게임 모드별 시세 분리 |
| **무게 효율** | ₽/kg 환산으로 운반 가치 비교 |
| **한 / 영 / 러** | UI 언어 즉시 전환 (한국어 · English · Русский 베타) |
| **📖 위키 링크** | 카드에서 바로 해당 아이템 위키 페이지 열기 |
| **장애 자동 대응** | 시세 원본(tarkov.dev)이 다운되면 예비 소스로 자동 전환해 조회 계속 |
| **자동 업데이트** | 새 버전 나오면 카드에 알림 → 한 번 클릭으로 설치 (설정에서 on/off) |
| **투명 오버레이** | 게임 위에 항상 표시, 자동 숨김, 위치 자유 이동 |

---

## 🛡️ 안전성 (밴 위험에 관해)

타르코프 커뮤니티에서 가장 걱정하는 부분이라 정직하게 적습니다.

### 🔓 코드 100% 공개 (오픈소스)
- 전체 소스: [github.com/pado8/tarkov-price-overlay](https://github.com/pado8/tarkov-price-overlay)
- MIT 라이선스 — 누구나 검토 · 빌드 · 포크 가능
- "메모리 안 읽음, 인젝션 없음"과 익명 통계가 정확히 무엇을 보내는지를 **코드로 직접 확인**할 수 있습니다

### 동작 방식
이 프로그램은 **화면 캡처 + 글자 인식(OCR)** 만 사용합니다.

- ❌ 게임 프로세스 메모리 읽기/쓰기 **안 함**
- ❌ DLL 인젝션 **안 함**
- ❌ 게임 윈도우 후킹 / 키보드 저수준 후킹 **안 함**
- ❌ 게임 파일 수정 **안 함**
- ❌ 검색 내용·화면·개인정보·IP 전송 **안 함**
- ✅ 일반 Win32 데스크탑 캡처(BitBlt) + 화면 위에 겹치는 투명 윈도우 + `RegisterHotKey`(OS 표준 단축키)
- ✅ 시세 데이터는 tarkov.dev 공개 API / 익명 사용 통계로 보내는 항목은 아래 개인정보 항목 참고

기술적으로는 **유튜브 녹화 프로그램이나 디스코드 화면 공유와 같은 카테고리**입니다. 메모리 핵 · ESP · 에임봇과는 완전히 다릅니다.

다만 **BSG/BattlEye가 명시적으로 허용한 도구는 아닙니다.** 정책은 언제든 바뀔 수 있으므로 사용에 따른 책임은 본인에게 있습니다. 현재까지 동일한 방식의 오버레이 도구로 밴된 사례는 보고된 바 없으나, 100% 보장은 누구도 할 수 없습니다.

### 🔏 개인정보 / 수집 데이터
앱 개선과 사용 규모 파악을 위해 **익명 사용 통계**만 수집합니다 (엔드포인트 `api.aquapado.com/priceoverlay/events` → Cloudflare Worker → Neon Postgres).

- ✅ 수집: 앱 실행/F2 사용 횟수, 앱 버전, 국가 코드, 익명 설치 ID(무작위 UUID — 같은 PC 를 한 번만 세려고 `%PROGRAMDATA%\TarkovPriceOverlay\install_id` 에 두므로 재설치해도 유지, 다른 PC 의 데이터 백업을 복원하면 그 ID 를 이어받음, 그 파일을 지우면 새로 만듦), 관리자 권한 실행 여부, 조회 실패 유형(empty/junk/no_match 카테고리만)
- ✅ 조회한 아이템 종류: 매칭된 **공개 아이템 ID**(검색어·OCR 텍스트 아님 — 많이 찾는 아이템·패치 후 신규 아이템 파악용)
- ✅ 환경·기능 사용: 모니터 해상도·배율, 주요 설정 값(언어·모드·지도·단축키 공유 등), 하루 요약(기능별 사용 횟수·응답 시간 중앙값·앱 CPU/메모리 사용량·비정상 종료 횟수), 설치판/포터블, 업데이트·사이드카 실패 유형(오류 번호·정해진 분류만)
- ❌ 수집 안 함: 검색어·OCR 원문, 화면 내용, 마우스 좌표, 게임 내 위치(아래 '지도 자료'의 스크린샷 좌표 숫자만 예외), 개인정보, IP
- ⚙️ 기본 ON, 첫 실행 1회 안내. 설정에서 끄면 '통계 끔' 1건만 보내고 그 뒤로는 보내지 않음 — 단 **v1.4.0부터 가이드 사이트와 연동한 PC는 설정에서 꺼 두었어도 같은 항목을 보냄**(연동한 적이 없는 PC는 설정대로). 피드백(설정 → ✉)도 같은 백엔드에 저장됨
- 🔓 수집 코드는 `src/App.tsx`의 `reportEvent` 참고
- 🗺️ 지도: 게임이 스크린샷을 저장할 때 **파일명에 적어 두는 좌표·방향**, 게임 `application` 로그의 맵 로딩 줄, 그리고 `output` 로그의 퀘스트 조건 경고 줄(스토리 챕터 진행 추정용)만 **이 PC 안에서** 읽습니다. 게임 메모리는 읽지 않습니다. 통계로는 **지도를 연 횟수**(직접 열기/스크린샷 자동), 로그에서 센 **맵·모드별 레이드 수**, 게임 빌드 번호, 자료에 없는 퀘스트의 공개 id·상인·진행 상태(한 번씩)를 보내고, 스크린샷 내용(사진)은 어디에도 보내지 않습니다. 좌표는 아래 '지도 자료'로만 보냅니다. 설정에서 끌 수 있고, "스크린샷 자동 정리"를 켜면 좌표가 적힌 스크린샷만 오래된 것부터 **휴지통**으로 보냅니다(영구 삭제 아님, 기본 꺼짐)
- 🗺️ 지도 자료(v1.4.0부터 익명 사용 통계에 포함): 통계를 보내는 PC는 스크린샷 파일 이름에 적힌 **맵·위치·방향 숫자만** 하루 한 번쯤 보냅니다(지도 기능 개발·개선용). 사진·날짜·시각·설치 ID 는 보내지 않고 무작위 익명 ID 로만 구분합니다. 보내는 코드는 `python-core/map_share.py`
- 💝 후원 확인(v1.4.1부터): 앱 버전마다 한 번(처음 켤 때·업데이트 뒤 첫 실행) 설치 ID·앱 버전·공식 빌드 확인값을 확인 서버(`aquapado-license.aquapado.workers.dev`)에 보내 후원 승인 여부를 확인합니다. 후원 명단에 있는 PC·후원 창을 연 PC 는 이 PC 를 구분하는 값의 해시(원래 값으로 되돌릴 수 없음)도 보내고, 그 뒤에도 주기적으로 다시 확인합니다. 보내는 코드는 `python-core/donor_check.py`

---

## 📦 다운로드

**[Releases 페이지](https://github.com/pado8/tarkov-price-overlay-releases/releases/latest)** 에서 둘 중 하나를 받습니다:

- **인스톨러** (`*-x64-setup.exe`) — 설치 마법사 권장
- **포터블** (`*-portable.zip`) — 압축 풀고 `tarkov-price-overlay.exe` 바로 실행

> ⚠️ **Windows SmartScreen 경고가 뜨는 경우**
> "추가 정보" → "실행"을 눌러주세요. 코드 서명 인증서 비용 문제로 서명을 안 했을 뿐, 악성코드가 아닙니다.

---

## 🎯 사용 방법

### 1. 첫 실행

- 트레이(우측 하단)에 아이콘이 등록됩니다
- **첫 실행 시 OCR 모델 다운로드** (약 1~5분, 1회만)

### 2. 인게임에서

1. 아이템 이름이 화면에 보이게 합니다 (인벤토리 호버, 바닥 아이템 조준 등)
2. **F2** 누름
3. 잠시 후 오버레이 카드에 시세 정보가 뜸 (위 첫 스크린샷처럼)

### 3. 검색 기록 — 시계 아이콘(🕒)으로 최근 조회 다시 보기

방금 본 아이템 또 확인하고 싶을 때 캡처 다시 안 해도 됩니다. 카드 우측 상단 🕒 클릭 → 최근 15개에서 한 번 더 조회.

![검색 기록 화면](assets/screenshots/02-history.png)


### 3-1. 탄약 비교 매트릭스 — 무기/탄약 캡처 시 자동 표시

무기나 탄약에 F2 누르면 같은 구경 탄 전체가 한 표로 정리됩니다. 관통력 내림차순 정렬, 현재 라운드 자동 하이라이트.

![탄약 매트릭스](assets/screenshots/04-ammo.png)

- **관통력 (Pen)**: 방탄을 뚫는 능력 — AC1-6 도트로 시각화 (● 확실히 / ◐ 운빨 / ○ 못 뚫음)
- **피해량 (Dmg)**: 한 발당 데미지 (방탄 뚫었을 때 기준)
- 트레이더에서 탄 살 때, 레이드에서 주운 탄 쓸만한지 즉시 판단

### 3-2. 하이드아웃 업그레이드 재료 — 시설별 필요 개수 표시

이 아이템이 어떤 하이드아웃 시설 업그레이드에 쓰이는지 카드에 자동 표시.

![하이드아웃 업그레이드 재료](assets/screenshots/05-hideout.png)

"무기 거치대 Lv1 ×1", "창고 Lv2 ×1" 같이 시설명 + 레벨 + 필요 개수를 한 줄로. 보관함에 모셔둘지 팔지 결정에 도움.

### 3-3. 퀘스트 자동 동기화 — 본인 진행 상황 즉시 인식

EFT 게임 로그를 직접 파싱해서 본인이 어떤 퀘스트를 완료/진행 중인지 시세 카드의 퀘스트 패널에 자동 표시.

![퀘스트 트래커](assets/screenshots/06-quest.png)

- ✓ 완료 (회색) / ▶ 진행중 (골드) / 미시작 (일반) 3단계 색상 구분
- 외부 API/토큰 불필요 — 파일 읽기만 사용 (안전)
- 설정 → 퀘스트 동기화에서 EFT 설치 경로 + 표시 모드 변경 가능

### 3-4. 지도 — 스크린샷 키 한 번으로 내 위치 기준 지도

게임 설정의 **스크린샷 키(기본 PrtScn)** 를 누르면 그 자리 기준으로 탈출구·트랜짓·진행 중 퀘스트 목표·보스 구역·메인 스토리 챕터 목표의 **방향·거리·층 차이**를 보여줍니다. 위치는 스크린샷을 찍을 때만 갱신되며, 게임이 **스크린샷 파일 이름에 적어 두는 좌표**와 게임 로그만 읽습니다(게임 메모리는 읽지 않음).

- 설정 → 지도 → **'스크린샷 찍으면 지도 띄우기'**: 스크린샷마다 지도가 자동으로 뜸
- 설정 → **'지도 나란히 보기'**: 창을 지금 있는 모니터에 꽉 채우고 시세 카드와 전체 지도를 나란히 표시 (모니터가 둘이면 하나를 통째로)
- 설정 → 지도 → **'지도 위치'**에서 왼쪽/오른쪽 선택. 선택은 저장되며 기본은 기존과 같은 오른쪽입니다. 세로 모니터에서는 시세 카드가 지도 위에 유지됩니다.
- **'조회 키를 게임에도 전달'**을 켜고 게임의 스크린샷 키를 조회 키와 같게 두면, 한 번 눌러 시세 조회 + 지도 갱신. 아이템을 읽으면 시세, 못 읽으면(인벤토리 밖) 지도가 뜹니다
- 시세로 조회한 열쇠가 **지금 맵에서 여는 문**도 지도에 표시
- 게임 스크린샷은 장당 5~7MB라 **'지도용 스크린샷 자동 정리'**를 켜면 좌표가 적힌 것만 오래된 순으로 휴지통에 보냅니다

![지도](assets/screenshots/07-map.png)

![지도 나란히 모드](assets/screenshots/08-wide.png)

지도 그림: [tarkov.dev SVG](https://github.com/the-hideout/tarkov-dev-svg-maps) (CC BY-NC-SA 4.0) · 타일 지도: 연구소·미궁 © Tarkov.dev, 쇄빙선 © TarkovBOT.eu · 게임 자료·좌표·아이템 그림: [tarkov.dev](https://tarkov.dev) · 스토리 목표 좌표: szepiz/tarkov-quest-data (CC0) · 일부 데이터(거래 불가 아이템 쓰임새·조립 예시): [Escape from Tarkov Wiki](https://escapefromtarkov.fandom.com) (CC BY-NC-SA) · 오픈소스 고지(MIT 원문): [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt)

### 4. 인식이 잘 안 될 때

설정의 **캡처 영역** 항목에서 X/Y 오프셋과 너비/높이를 조정 — 아이템 이름 텍스트가 캡처 영역 안에 들어오도록 맞추면 됩니다.

**v1.0.8부터 더 쉬워졌어요:**
- 🔴 빨간 박스 (주영역) + 🟡 노란 박스 (땅바닥) 가 커서 따라다니는 **라이브 미리보기** — 게임 인벤 위에 박스 위치가 즉시 보임
- 슬라이더로 드래그 + 숫자 클릭해서 직접 입력
- "해상도 자동 조정" 버튼으로 QHD/4K 한 번에 보정

| 설정 | 기본값 (1080p) | 의미 |
|---|---|---|
| X 오프셋 | `10` | 마우스 커서 기준 가로 시작점 (px) |
| Y 오프셋 | `-75` | 마우스 커서 기준 세로 시작점 (px) |
| 너비 | `300` | 캡처 영역 너비 |
| 높이 | `70` | 캡처 영역 높이 |

> QHD/4K 사용자는 첫 실행 시 자동 스케일링됩니다. 안 맞으면 설정 → 캡처 영역 → 수정 → "해상도 자동 조정" 클릭.

### 5. 오버레이 위치 이동

카드 빈 곳을 **드래그**하면 어디든 옮길 수 있습니다 (위치 자동 저장).

---

## ⚙️ 설정 & 커스터마이징

기어(⚙) 아이콘 클릭하면 설정창이 펼쳐집니다.

![설정 화면](assets/screenshots/03-settings.png)

| 항목 | 설명 |
|---|---|
| 언어 | 한국어 / English |
| 게임 모드 | PVP / PVE (가격 데이터가 분리되어 있음) |
| 단축키 | 가격 조회 단축키 (기본 `F2`) |
| 카드 토글 단축키 | 오버레이 표시/숨김 (기본 `Shift+F2`) |
| 소리 알림 | 조회 완료 시 띵 소리 |
| 표시 시간(초) | 카드 자동 숨김까지 대기 시간 (1~60초) |
| 폰트 크기 | 12px ~ 20px |
| 표시 항목 | 24h 범위 / 직전 거래 / 무게 효율 / 구매처 / 바터 / 제작 / 하이드아웃 업그레이드 / 퀘스트 개별 ON/OFF |
| 패널 기본 펼침 | 바터·제작·퀘스트 패널을 처음부터 펼쳐서 표시 |
| 자동 업데이트 확인 | 실행 시 새 버전 자동 확인 |
| 고급 설정 | OCR 오인식 직접 교정 (`misread → correct name` 매핑 저장) |

표시 항목 다 끄면 카드가 거의 비어보일 만큼 미니멀하게, 다 켜면 위 첫 스크린샷처럼 풀 정보로 — 본인 플레이 스타일 맞게 조정.

---

## ❓ 자주 묻는 질문

**Q. 이 프로그램은 무엇인가요?**
A. Escape from Tarkov를 하면서 아이템 시세를 알트탭 없이 확인하는 Windows 오버레이입니다. 게임 안에서 아이템에 마우스를 올리고 F2를 누르면 화면 위에 반투명 카드가 떠서 플리마켓 시세, 상인 최고가와 구매처, 양방향 바터, 은신처 제작·업그레이드 필요 개수, 그 아이템이 필요한 퀘스트와 본인 진행 상황까지 한 번에 보여줍니다.

**Q. 무료인가요?**
A. 네, 무료입니다. MIT 라이선스 오픈소스라 GitHub에서 전체 코드를 확인하고 직접 빌드할 수도 있습니다.

**Q. 게임 안에서 진짜로 작동하나요? 알트탭 안 해도 되나요?**
A. 네, 게임 위에 그려지는 투명 오버레이라 알트탭이 필요 없습니다. 타르코프 그래픽 설정을 "테두리 없는 전체화면"으로 두고(독점 전체화면은 OS가 모든 오버레이를 차단), 앱을 관리자 권한으로 실행해야 단축키가 게임에 전달됩니다.

**Q. 시세 데이터는 어디서 오나요? 그 서버가 죽으면 어떻게 되나요?**
A. 커뮤니티가 운영하는 공개 API tarkov.dev에서 가져옵니다. 게임 메모리나 계정 정보는 전혀 쓰지 않습니다. 장애가 생기면 자동으로 예비 데이터 소스로 전환해 조회가 계속됩니다.

**Q. 어떤 언어를 지원하나요?**
A. UI는 한국어·영어·러시아어(베타)입니다. 아이템 인식은 게임 클라이언트 언어를 읽으므로 설정의 언어를 게임 언어와 맞춰주세요.


**Q. F2를 눌러도 아무 반응이 없어요.**
A. 첫 실행 후 OCR 모델 다운로드 중일 수 있습니다 (최대 5분). 이후에도 안 되면 설정에서 단축키를 다시 등록해보세요. 다른 프로그램이 F2를 점유하면 충돌할 수 있으니 다른 키로 변경도 시도해보세요.

**Q. 바탕화면에선 F2 잘 되는데 타르코프 안에서만 무반응이에요.**
A. 권한 차이 때문입니다. 타르코프는 BattlEye가 **관리자 권한**으로 실행시키는데, 본 앱은 일반 권한이라 Windows UIPI 정책에 의해 게임 포커스 상태에서 키 입력이 차단됩니다.

**해결**: `tarkov-price-overlay.exe` 또는 바로가기 **우클릭 → "관리자 권한으로 실행"** 해주세요. 매번 누르기 귀찮으시면 바로가기 속성 → 호환성 → "관리자 권한으로 이 프로그램 실행" 체크해두면 더블클릭만으로 항상 관리자 권한으로 뜹니다.

(메모리 후킹/저수준 키 후킹으로 우회 가능하지만 BattlEye 탐지 위험 때문에 안 합니다. 안전한 방식 유지하면서 작동시키려면 권한 맞춰주는 게 정답이에요.)

추가로, 타르코프 그래픽 설정이 **독점 전체화면(Exclusive Fullscreen)** 일 경우는 그래픽 설정에서 **"테두리 없는 전체화면(Borderless Fullscreen)"** 으로도 바꿔주세요. 독점 전체화면은 OS 자체가 모든 외부 오버레이를 차단해서 어떤 도구도 동작 못 합니다.

**Q. 인식이 잘 안 되거나 엉뚱한 아이템이 나와요.**
A. 위 "캡처 영역" 부분 참조. 아이템 이름 텍스트만 캡처 박스 안에 들어오도록 X/Y 오프셋을 미세 조정하세요.

**Q. 같은 아이템을 자꾸 잘못 읽어요.**
A. 설정 → **고급 설정** ON → 오인식 → 정답 매핑을 저장할 수 있습니다. 다음번부터 자동 보정.

**Q. PVE인데 가격이 이상해요.**
A. 설정 → **게임 모드**를 PVE로 변경하세요.

**Q. 듀얼 모니터 / 4K / 125% 배율인데 좌표가 이상해요.**
A. Per-monitor DPI 처리되어 있어 동작합니다. 그래도 어긋나면 캡처 영역 X/Y 오프셋으로 보정하세요.

**Q. 설치 시 SmartScreen / 백신 경고가 떠요.**
A. 코드 서명 인증서 미적용 때문입니다. "추가 정보 → 실행"으로 진행하세요. 자세한 동작 원리는 위 "안전성" 섹션 참조.

**Q. 밴 안 당하나요?**
A. 위 "안전성" 섹션 참조. 화면 캡처 + OCR 방식이라 메모리 핵·ESP와는 완전히 다른 카테고리입니다. 단, BSG가 명시 허용한 건 아니므로 사용 책임은 본인에게 있습니다.

**Q. X 누르면 어디로 가나요?**
A. 트레이로 숨김. 다시 띄우려면 F2 또는 트레이 아이콘 클릭. 완전 종료는 트레이 아이콘 우클릭 → 종료.

**Q. 의견·버그 제보는 어디에 하나요?**
A. [GitHub Issues](https://github.com/pado8/tarkov-price-overlay-releases/issues) 또는 이메일 floe9235@gmail.com

---

## 📜 업데이트 내역 (요약)

- **v1.4.5** — **게임을 오래 켜 두면 지도가 몇 초씩 늦게 따라오던 것 수정**(스토리 '자동'을 켠 경우) + **탈출구 이름 끝에 조건 꼬리표**((GPS)·(가방X)·(근력7)·(UN·€150)·(레버)처럼 누르지 않아도 보임) + **탈출구를 누르면 요금·필요한 물건 표시** + **시즌 2 탈출구 조건 추가**(세관 Trailer Park GPS · 인터체인지 Exit to Railway 근력 7·Roadside Pipeline 배낭 · 그라운드 제로 지구력 5 · 해안선 Tunnel 지력 7 · 시내·등대 UN 탈출구 · 늦게 열리는 탈출구, 직접 확인하지 못한 줄은 '확인 중') + **열쇠를 눌러도 나오는 곳이 안 뜨던 것 수정**(여러 열쇠가 섞여 나오는 자리만 있는 열쇠 64종 · 지금 맵에 없으면 어느 맵에 나오는지 표시)
- **v1.4.6** — **건물 입구 표시**(지상에서 건물로 들어가는 자리를 노란 막대로, 10개 맵) + **UNTAR 구역 표시**(시즌 모드 — 봉쇄 구역·검문소·차단기·보급품 상자, 7개 맵) + **반복 과제(일일·주간) 직접 넣기**(지도 목록·시세 카드에 보이고 완료하면 저절로 지워짐) + **스크린샷 없이 맵 골라 지도 보기**(나란히·미니맵) + **시즌 2 퀘스트 추가**([UNTAR Control] 배선 작업 자리 4곳 · Rerouting... 등 4개는 직접 추가 · 자리 자료 없는 목표도 목록에 글로) + **카드 오른쪽·아래쪽 버튼이 안 눌리던 것 수정**(화면이 모니터 배율보다 크게 그려지는 PC) + **나란히 창이 다시 켜면 원래 모니터로 돌아가던 것 수정** + 고정한 열쇠가 나오는 곳을 칩에 표시
- **v1.4.7** — **시즌 2 퀘스트 추가·게임 번호로 정리**([UNTAR Control] 경로 변경 중... 보고서 자리 포함) + **시즌 2 탈출구 조건 정리**(해안선 Path to Lighthouse GPS·Climber's Trail 파라코드·Red Rebel, 등대 UN Road to Reserve V-Ex 등) + **배틀 패스 문서 자리 62곳**(시즌 2) + **지도에 빠져 있던 상자 374개 추가**(인터체인지 139 · 등대 135 · 해안선 48 · 삼림 25 · 세관 20 등 8개 맵) + **세로 모니터에서 지도를 더 크게**(지도 밑 목록이 짧으면 남는 자리를 지도가 씀 · 따로 뜬 지도 창 '이 모니터에 꽉 채우기' 단추) + **시세 모드 자동 전환**(지금 하는 게임 모드에 맞춤, 되돌리기·끄기 가능) + **파티원만 하는 퀘스트도 내 지도에**·파티 창 접기 + **퀘스트 추가·게임 번호로 정리**([UNTAR Control] 경로 변경 중... 보고서 자리 포함) + 퀘스트 점을 맨 위에·처음 설치한 PC 에서 맵 목록이 비던 것 수정
- **v1.4.8** — **시즌 2 차량 탈출구가 두 줄로 나오던 것 수정** + **시즌 2 퀘스트 목록 정리**(새 퀘스트 12개·크리스마스 퀘스트 추가, 없어진 16개 제외 · In and Out 받음·완료 인식 · 등대 '솔직한 리뷰' 정찰 자리) + **시즌 2 보스·막힌 협동 탈출구·BTR 반영** + **시즌 플리마켓이 닫혀 있는데 상인 가격이 플리 시세로 보이던 것 수정** + 배틀 패스 문서를 미니맵에도 표시 + **열쇠를 조회하면 퀘스트에 필요한지 표시**(문 열기·건네주기 구분) + **비슷한 이름의 다른 탄이 나오던 것 수정** + **자동 조회가 같은 아이템을 되풀이해 조회하던 것 수정** + 조명탄이 필요 없는 탈출구 6곳 표기 수정 + 지도에서 누른 퀘스트에 가이드 열기·'했음' 버튼 + 퀘스트를 깨야 열리는 제작·상인 판매에 자물쇠 표시 + 메모리 사용량 약 13% 줄임
- **v1.4.4** — **시즌 2(게임 1.4.0.0) 대응**: 시즌 모드 지도에서 **탈출구를 누르면 시즌 조건 표시**('Not hostile to UN Force' 세관·삼림·인터체인지·해안선·그라운드 제로 9곳 · 그라운드 제로 Meat Truck Hatch 의 배낭 조건 · 삼림 북쪽 UN 탈출구의 배낭 조건 · 삼림 Outskirts 의 GPS 아이템 조건) + **그 판에 PMC 에게 열린 스캐브 탈출구를 PMC 지도에** + **맵 이름을 눌러 바로 다른 맵 고르기** + 새 맵 End of the Line 을 이름으로 인식(지도 그림은 아직 없음) + 시즌 플리마켓이 아직 열리지 않았을 때의 카드 안내 + 새 시즌에 지난 시즌 퀘스트 기록을 넘기지 않음 · 시즌 2 Peacekeeper 퀘스트 2개 + 게임 1.4.0.0 에서 이름이 바뀐 탈출구 인식 + 받아 둔 업데이트가 게임을 먼저 켜는 PC 에서 설치되지 않던 것 수정
- **v1.4.3** — **지도를 따로 뜨는 창으로 + 열쇠 나오는 곳 지도 고정 + 시즌 모드 지도**: **지도를 따로 뜨는 창으로 띄우기**(시세 카드는 게임 화면에, 전체 지도는 다른 모니터에 · 설정 › 지도) + 퀘스트 목록의 **🔑 열쇠를 누르면 나오는 곳을 지도에 고정** + **시즌 모드 지도가 시즌 자료를 읽음**(시즌 전용 탈출구·새 보스) + 지도 넓게 보기 + '항상 맨 위에 두기' 끄기 + 퀘스트 열쇠 '필수 아님' 표시 + 그라운드 제로 지뢰 자리 + **이전 버전으로 되돌리기**·새 버전 나눠서 배포 + 화면·엔진 버그 14개
- **v1.4.2** — **v1.4.1 에서 안 되던 것 수정**: 열쇠를 조회하면 나오는 **그 열쇠가 나올 수 있는 자리**, **열쇠 자리 📌 지도 고정**, **파티 퀘스트 공유**가 v1.4.1 에서 동작하지 않던 것 + 설정 › 조회 탭에 잘못 나오던 안내 두 줄 제거
- **v1.4.1** — **퀘스트 열쇠 자동 표시 + 빠진 퀘스트 48개 + BTR 출발 시각 맞춤 + 처음 화면 언어**: 진행 중 퀘스트에 필요한 열쇠는 **'내 열쇠'로 자동 표시**(끝나면 저절로 해제 · 손으로 끈 기록은 PVP·PVE 따로) + **빠진 퀘스트 48개**(17개와 Forklift Certified·Capacity Check 는 로그로 자동, 나머지는 '직접 퀘스트 추가하기'에서) + **BTR 예상 위치를 게임 로그 출발 신호로 시각 맞춤** + **처음 켤 때 화면 언어를 윈도우 언어로**(이미 쓰던 PC 는 그대로) + 시세 조회 오인식 줄임 + 지도 보스 확률 PvE·PvP 구분 · 한국어 화면 탈출구 이름을 게임 표기대로 · 러시아어·중국어 화면 탈출구 이름을 게임 번역으로 + 업데이트 서명 안 버전 대조 + 고침: 단축키 녹화가 안 풀려 F2 먹통 · UAC '아니요' 때 앱이 사라짐 · 업데이트 확인 실패가 '최신'으로 보임 · 깨진 퀘스트 상태 파일로 엔진이 안 켜짐 · 반쯤 쓰인 퀘스트 알림을 놓침 · 레이드 뒤에도 시계가 돎 등
- **v1.4.0** — **레이드 시계 + BTR 예상 위치 + 스위치 표시**: 지도 오른쪽 위에 **레이드 남은 시간**(게임 로그 기준이라 스캐브로 늦게 들어가도 맞음 · 10분 아래 빨강 · 큰 지도·나란히·미니맵) + 시내·삼림·등대 **BTR 예상 위치**(BTR 은 판마다 1대 — 노선 4개 중 어느 것인지 몰라 후보 자리를 '예상1~4'로 표시, 누르면 정차·출발까지·오차 · 게임 로그로 대조 확인) + 지도 **'스위치' 층**(전원·레버·버튼·함정 스위치, 탈출구를 여는 스위치는 '→ 탈출구') + **미니맵에서 바로 맵 바꾸기**(따로 뜬 미니맵 창 포함) + **'직접 퀘스트 추가하기'**(안 끝낸 퀘스트 전체에서 검색해 진행 중에 추가) + 🛠 로 시작하는 서버 점검 공지는 켤 때 10초 팝업 + 고침: 보스·광신도 구역 안 탈출구·스위치가 안 눌리던 것 · 미니맵에서 시세 카드로 돌아오면 카드가 잘리던 것 · 축소하면 트랜짓 이름표가 먼저 사라지던 것 · CPU 명령 오류로 엔진이 꺼지는 PC 안내·진단 보강 + 지도 자료 보내기를 익명 사용 통계에 합침(예전에 지도 자료 보내기를 끈 PC는 보내지 않음)
- **v1.3.9** — **열쇠가 나오는 곳 + 배틀 패스 문서 + 파티 추천 + 설정 정리**: 열쇠를 조회하면 **그 열쇠가 바닥에 나올 수 있는 자리**(지금 맵의 자리 수·가장 가까운 거리, 다른 맵이면 맵별 개수)를 카드에 보여 주고 지도에 청록 점으로, 📌 로 지도에 고정 + 지도에 **'배틀 패스 문서' 층**(문서가 나온 적 있는 자리 216곳, 11개 맵) + **루팅 상자 층** 다시 켬(종류별 필터) + 퀘스트 목표별 **'했음' 표시** + 파티원끼리 진행 퀘스트를 공유해 **'같이 하기 좋은 맵' 추천** + 미니맵 **잠깐 가리기 키·켜고 끄기 키**, 미니맵 기본 배율 120m + 지도 목록에 '남은 거리 · 방향 · 높이' 안내 + 건스미스 퀘스트 무기를 조회하면 **'건스미스 무기' 블록** + 무기 프리셋도 탄 매트릭스 + 가방이 가득 찼을 때 '공간 부족' 띠로 조회 + 거래 화면 가격이 이름 뒤에 붙어 **비싼 프리셋으로 잘못 맞추던 문제 수정** + 스캐브 레이드에서 공용 탈출구가 사라지던 문제 수정 + 설정창 **탭 6개로 정리**(설명은 ⓘ 로 접고 드물게 쓰는 것은 '고급') + 퀘스트 한국어 이름 44개를 게임 표기로 + BTR 정류장 이름은 게임 표기(영어) 그대로 + CPU 명령 오류로 엔진이 꺼지는 PC 는 **안전 CPU 모드**로 자동 재시작 + 보안 강화(엔진 입력 검사·출시판 DevTools 끔·라이브러리 업데이트) + 개인정보 안내를 실제 보내는 것에 맞춤
- **v1.3.8** — **레이드가 끝나면 지도가 저절로 내려가요 + 퀘스트 위치 정정 + 시즌 대비**: 레이드가 끝나면 **미니맵을 숨기고 나란히 보기 창을 내림**(다음 판 로딩 때 다시) + **탈출구 목록(O 두 번) 스크린샷 한 장이면 내 탈출구만** + **퀘스트 위치 전수 정정**(어긋난 자리·높이, '지역 이동' 목표, 여러 후보 자리 모두 표시, 퀘스트 열쇠 10건) + **자동 조회**(F2 없이 아이템 이름 상자가 뜨면 시세 카드 — 설정 › 단축키에서 켜기, 켜고 끄는 단축키) + 검사하지 않은 아이템 안내·뒤바뀐/반쪽 이름 조회 + **시즌 종료·새 시즌 대비**(퀘스트 초기화·프레스티지 자동 감지, 시즌 시세 없을 때 모드 바꾸기 안내, 시장 가격 멈춤 표시) + **위험 구역 정리**(맵 밖 저격 구역·지뢰·빨간 박스를 겹치지 않는 빨간 영역 하나로) + **보스·광신도 구역**(손으로 고친 자료, PVE 보스·확률, 층별 보스 구역, 공장 '야간에만'·그라운드 제로 '21레벨 이상' 광신도) + 'BTR 정류장' 칩 · 지도 층 바꾸기 단축키 · 맵별 지도 배율 기억 · 지도 목록에서 같은 지도의 변형 빼기
- **v1.3.7** — **지도 정리 + 퀘스트·스토리 정확도**: 다른 프로그램(Anki 확장 AnkiConnect 등)이 포트 8765 를 쓰면 **시세 엔진이 끝내 안 뜨던 문제 수정**(18765·28765 로 자동 전환) + 설정의 게임 모드와 실제로 하는 모드가 달라 지도에 **'진행 중 퀘스트를 못 찾았어요'가 뜨던 문제 수정**(게임이 켜져 있으면 게임 로그의 모드를 따름) + 시세 카드에 **'지금 게임은 PVE 같아요 — PVE로 바꾸기'** 안내 + 툴팁이 없는 곳에서 F2 를 누르면 **엉뚱한 아이템이 뜨던 문제 수정** + 지도에서 **퀘스트 점이 두 개씩 겹쳐 찍히던 문제 수정**(같은 자리 목표는 한 점) + 지도 이름표·지역명·층 표시·보스 표시가 서로 덮던 것 정리 + 보스 구역을 건물 단위로 잘게·광신도는 따로·맵 전체 보스는 지도 왼쪽 위·'군즈' 이름 + **스토리 진행 추정 개선**(받은 단계를 잃던 문제·끝낸 앞 단계가 같이 나오던 문제, 목표 자료가 없는 단계는 흐리게) + 게임 로그에 기록이 없는 퀘스트를 지도에서 **직접 '진행 중'으로 표시** + '와이프 리셋' → **'퀘스트 진행 새로 시작'**(프레스티지 때도 씀) + 느린 PC 에서 시세 엔진 시작을 실패로 보던 문제 수정 + 지도 자료 보내기에서 은신처·메뉴 스크린샷 제외 + 파티·지도 자료·백업·사이트 연동 요청에 공식 빌드 확인값을 함께 보냄(설치 번호로 만든 값, 새 요청 없음) + 익명 통계 보강(새 서버 요청 없음)
- **v1.3.6** — **앱 꺼짐 수정 + 데이터 백업**: 게임 중 앱이 **중간중간 저절로 꺼지던 문제 수정**(창 여러 개를 쓰는 동안 드물게 생기던 충돌) + 앱 창을 누른 상태에서 F5 를 누르면 화면이 새로고침되고 그 뒤로 **F2 조회가 아무 반응 없던 문제 수정**(앱 창의 F5·Ctrl+R 새로고침을 막음) + **데이터 백업**: 가이드 사이트 '내 오버레이 데이터 백업'에서 설정·진행도(은신처·퀘스트 완료·진영·프로모)를 백업하고, 복원은 앱에 뜨는 확인 창에서 수락(결과는 화면 띠로 알림 · 다른 PC 의 백업을 복원하면 설치 번호도 이어받음) + **지도 글자 크기** 80~200%(지도 아래 '지도 글자 크기' — 이름표·지역명·파티원 이름, 미니맵도 같이 · 4K 화면용) + 지도 아래 '설치 점검'·'이 앱이 읽는 것'은 설정 맨 위에만 둠 + 가이드 사이트에서 체크한 스토리 목표로 앱 지도를 가리던 기능을 끔 + 오래된 버전에 업데이트 안내 한 줄을 띄울 수 있게 + 익명 통계 보강(조회 실패 종류·비정상 종료 횟수 등, 새 서버 요청 없음)
- **v1.3.5** — **재입고 알림 + 조회 안정화**: **상인 재입고 알림**(설정, 기본 꺼짐 — 고른 상인이 물건을 다시 채우기 n분 전 윈도우 알림 + 화면 띠, 상인 칩 🔔 받음 · 🔕 안 받음) + **레버·전원 탈출구**를 누르면 눌러야 하는 스위치를 순서대로 강조 + **내 탈출구만** 인식 개선(게임에서 O 로 탈출구 목록을 연 뒤 찍은 스크린샷은 바로 목록으로 읽고, 연달아 찍어도 건너뛰지 않음) + 캡처 상자가 빗나가면 **커서 주변에서 툴팁을 직접 찾아 읽고 상자를 맞춤**(스크린샷 키 공유 포함 · 직접 바꾼 상자는 5번 연속 빗나갈 때만 옮기고 카드에 '되돌리기') + 캡처 설정 '초기화'가 자동 맞춤을 막던 문제 수정 + 카드 책 버튼: 열쇠는 가이드 열쇠 상세로 + 둘러보기를 11단계로 줄이고 첫 조회 뒤 이어 볼지 묻기 + 받은 업데이트 파일을 보관해 다음 실행 때 다시 받지 않음 + 작업 표시줄을 눌러 숨긴 카드 다시 띄우기 + 앱이 비정상 종료돼도 시세 엔진이 남지 않게 · 포트 8765 를 다른 프로그램이 잡고 있으면 기다림 + 조회 키가 게임에 안 닿으면 관리자 권한 안내를 먼저 + 빈 화면이 반복되면 설명서로 안내 + 지도 자료 보내기: 앱 실행 때 묻던 창을 없앰(켠 사람만 하루 한 번 보냄) + 레이드 준비 버튼은 가이드 사이트 '레이드 준비'와 내용이 달라 잠시 뺌
- **v1.3.4** — **지도 표시 정리**: 지도의 루팅 상자 층과 잠긴 문의 근처 상자 수를 뺐습니다. 여는 열쇠 이름과 내 열쇠 표시는 그대로입니다.
- **v1.3.3** — **지도 정보 확장 + 창·지도 안정화**: 지도에 **루팅 상자**(7묶음 색 점, 묶음별 켜고 끄기) + 잠긴 문의 **여는 열쇠·근처 상자 수**·가진 열쇠 표시 · 이동 자취 · 남은 레이드 시간(어림) + **레이드 준비**(맵의 퀘스트 목표·탈출구 조건·보스 확률·위험·챙길 것을 한 화면에) + **구역 이름표**(한·영·러) + **지도 크기 직접 조절**(지도 아래 '지도 크기' → 가장자리 손잡이로 가로·세로) + 나란히 보기 **지도 위치 위·아래**(세로 모니터, 피드백 #62) + **설치 점검**(설정) + 가이드 스토리 페이지에 '앱 기준 진행 중' + 지도 관련 버튼을 지도 바로 아래 한 줄로 + **캡처 상자 자동 맞춤**(울트라와이드 예전 설치·다른 모니터, 직접 조정한 상자는 그대로) + 책 버튼 → 가이드 아이템 사전 + F2 로 띄운 뒤 나란히 보기를 켜고 끄면 창이 사라지던 것·번쩍임·지도 아래 줄 잘림·지도 크기 바꿀 때 카드 떨림 수정 + 상태가 어긋나던 곳 정리(✕ 두 번째 숨김·고른 맵 풀림 등) + 스마트 앱 컨트롤 대응 + 이 PC 안 시세 엔진 보안 강화 + 엔진이 계속 꺼질 때 오류 이름을 진단 기록에
- **v1.3.2** — **지도 편의 개선**: 지도 나란히 보기에서 **지도를 왼쪽/오른쪽** 중 고르기(설정 → 지도 → 지도 위치, 기본 오른쪽 — 기여: ahastings 님, 감사합니다!) + 미니맵을 화면 모서리·가장자리 가까이 놓으면 **자석처럼 붙기**(설정에서 끄기) + **나란히 보기(옆 모니터 큰 지도)를 켠 채 게임 화면 위에도 미니맵**(설정) + 지도의 **파티·미니맵 버튼이 목표 목록 아래로 밀려 화면 밖**에 있던 문제 → 맵 선택·크기와 함께 지도 바로 아래 한 줄로 + 받아 둔 업데이트가 PC 를 꺼도 **다음에 앱을 켤 때 설치**(게임 중이면 미룸) + 가이드 사이트 메인 스토리에서 체크한 목표가 앱 지도에서 빠지게(앱 쪽 문제로 연동이 안 되던 것, 챕터 페이지를 열기만 해서는 지도 챕터가 안 바뀜) + 4K 화면에서 아이템 읽기가 더 빨라짐 + 지도 자료 보내기(켠 경우): 맵을 모르는 스크린샷 좌표는 보내지 않음 · 받기를 멈추면 앱도 보내기와 묻는 창을 멈춤 + 출처·라이선스 표기 정리(설정 맨 아래 · THIRD_PARTY_NOTICES.txt)
- **v1.3.1** — **처음 사용자 둘러보기 + 안정·속도 개선**: 처음 켜면 **둘러보기**가 머리글 버튼을 하나씩 짚으며 설명(F2·창 옮기기·최근 검색·지도·나란히·설정·숨기기 — 지도·나란히 보기는 직접 열어 레이어·내 탈출구·지도 도구·파티·창 크기 조절까지, 설정에서 다시 보기) + 설정을 연 채 창을 옮기면 버벅이고 글자가 떨리던 문제(125% 배율에서 멈춘 뒤에도 계속 떨림) 수정 + 배율이 다른 모니터로 옮기거나 두 모니터 경계에 걸쳐 두면 창이 왔다갔다·글자가 흔들리던 문제 수정 + 미니맵·카드가 장비창을 가리면 설정 **'마우스를 올리면 비켜 주기'**(게임 중 마우스를 올리면 투명해지고 아래를 그대로 클릭, 기본 꺼짐 — 피드백 #58 · 오버레이를 눌러야 할 땐 Ctrl 을 누른 채 올리면 안 비킴) + 레이드 **로딩 화면부터 지도가 그 맵으로**(탈출구·퀘스트 위치 먼저, 내 위치·거리는 첫 스크린샷부터) + 탈출구 목록 스크린샷에서 내 탈출구를 일부 놓치던 문제 수정(시내 6개 중 4개 등) + PVE 에서 PMC 로 시작해 탈출구 목록을 찍어도 지도 칩이 PMC 로 안 바뀌던 문제 수정(지난 레이드 진영이 남던 것 + 내 탈출구로 판정) + 게임 중 스크린샷·조회 순간 프레임 드랍 완화(글자 읽기 코어 제한·시세 엔진 우선순위 낮춤·스크린샷 키 공유 시 툴팁 없으면 건너뜀) + 보낸 피드백에 개발자가 답장하면 앱에 **'💬 개발자 답장'**으로 표시(익명 그대로) + 앱을 켜고 처음 지도를 열 때 ~5초 기다리던 것 → 바로 + 카드·미니맵을 띄워 둔 동안과 가만히 있을 때 CPU 사용을 절반 이하로 + 시세 목록은 쓰는 게임 언어·모드만 받아 10분마다 CPU 가 잠깐 튀던 것 감소 + 게임 언어를 바꾼 뒤 '최근 검색' 기록을 누르면 '검색 결과 없음'이나 이름이 비슷한 다른 아이템이 뜨던 문제 수정 + 1.2.7 부터 F2 응답이 느려진 PC(특히 1920×1080)에서 다시 빨라짐(툴팁 대기 판정이 2560×1440 이 아닌 화면에서 빗나가던 것 수정 + 그래도 빗나가면 앱이 스스로 알아챔) + 앱을 껐다 바로 켜거나 업데이트 직후 시세 엔진이 한 번 죽었다 다시 뜨던 것 수정(포트 대기) + 켠 직후엔 '켜지는 중' 안내 + 백신이 시세 엔진(tarkov-server.exe)을 격리하면 '자동 복구 중' 대신 바로 복원·예외 방법 안내 + 처음 사용자에게 상단 아이콘 이름·꼭 만지는 설정에 설명 한 줄 + 위키 데이터 출처 표기(지도 안내·설정 맨 아래) + **지도 자료 보내기(선택)**: 앱을 켜면 한 번 묻고(기본 꺼짐), 켜면 스크린샷 좌표 숫자만 하루 한 번쯤 보내 지도 개선에 씀 — 설정 체크로 끄기
- **v1.3.0** — **👥 파티 방 + 🗺️ 지도 대개편**: 지도 패널의 **파티** → 방 만들기·6자리 코드로 친구 위치가 서로의 지도에(최대 5명, 닉네임·별명) + **미니맵 모드**(머리글 없이 지도만 작게 게임 위에, ⠿로 옮김) + 퀘스트 점을 **보고 있는 층 기준**으로(다른 층은 흐리게 + 층 이름, 누르면 그 층) + **내 탈출구만**(탈출구 목록(O)을 연 채 스크린샷을 찍으면 이번 레이드에서 쓸 수 있는 탈출구만) + **PMC/스캐브 레이드 자동 구분**(탈출구 칩) + 리저브 지도 그림이 남북으로 어긋나던 것 수정 + 스크린샷 반영 1초→0.4초 + 맵을 고르기 전에도 지도 옵션 표시. 카드: **플리 실수령**(수수료 뺀 값)·보관 안내·시세 없는 아이템의 쓰임새·**내 진영**(BEAR/USEC — 반대 진영 퀘스트 제외). 처음 사용자용 **시작 카드**(F2·스크린샷 키·⚙)와 설정 맨 위 **사용 설명서** 버튼([사이트 설명서](https://tarkov.aquapado.com/guide/manual/)), **작업표시줄에 표시**(기본 켬, 끄면 트레이만), **중국어 간체 UI**(기여자 번역). 수정: 마우스를 올리면 카드가 사라지던 문제(#55), 카드를 모니터 넘겨 끌면 사라지던 문제, 창이 최대화되면 커졌다 줄어들던 문제, 조회 키=스크린샷 키일 때 인벤토리 밖 스크린샷마다 '조회 중'이 뜨던 것. 피드백에 **진단 정보 함께 보내기**(선택, 기본 꺼짐).
- **v1.2.7** — **인벤토리 툴팁 기다려 읽기**: 툴팁이 뜨기 전에 F2를 눌러도 툴팁이 뜰 때까지 잠깐(최대 0.6초) 기다렸다 읽어 칸 글자를 잘못 읽지 않음(바닥 이름표는 기다리지 않음) + 빈 곳 F2 오매칭 대폭 감소 + Shift를 F2보다 먼저 떼면 조회가 한 번 더 되던 문제 수정 + **새 아이템 대응**: 못 찾으면 아이템 목록을 바로 다시 받고, 카드에 **'거래 불가'(플리 금지)와 '아직 시세 없음'(새 아이템)** 구분, 게임 업데이트 직후엔 안내 + 카드·퀘스트·은신처의 📖 버튼이 **우리 가이드**를 엶 + 첫 설정 도움 상자(F2 3번 연속 실패 시 캡처 영역 맞추기) + **지도**: 나란히 모드 창 크기·위치 조절·기억(피드백 #54), 세로 모니터면 카드 위·지도 아래(피드백 #53), Shift+F2로 지도 패널도 같이 숨김, 🔒 화면 잠금(새 스크린샷이 와도 보던 화면 유지), '내 위치 크게', **'차량 탈출구 이용' 같은 탈출 목표 퀘스트도 지도에 표시**(그라운드 제로 '불타는 바퀴' 등), 퀘스트가 안 보일 때 이유 한 줄 + 조회 키를 게임에도 전달할 때 Shift+F2로 숨긴 뒤 스크린샷 때문에 다시 뜨던 문제·빈 칸 F2에 지난 카드가 남던 문제 수정 + 포터블 → 설치판 원클릭 전환 + 첫 실행 통계 안내 문구를 실제 수집 항목에 맞춤
- **v1.2.6** — **🗺️ 지도 추가 (신기능)**: 게임의 스크린샷 키(기본 PrtScn)를 누르면 **내 위치 기준으로 탈출구·트랜짓·진행 중 퀘스트 목표·보스 구역·메인 스토리 목표의 방향과 거리**를 지도에 표시 + 설정 **'지도 나란히 보기'** — 모니터를 꽉 채워 왼쪽 시세 카드·오른쪽 전체 지도(듀얼 모니터면 하나를 통째로) + 시세로 조회한 **열쇠가 지금 맵에서 여는 문** 표시 + 게임 메모리는 읽지 않고 스크린샷 파일 이름의 좌표와 게임 로그만 읽음. 세부: 투어·바티야 등 **스토리 챕터 10개의 목표 위치**(보라 점)와 게임 로그로 **지금 하는 챕터 자동 추정** · 보스 구역은 스폰 점을 둥글게 감싼 윤곽(구역을 모르면 해골 배지만), 등대 군즈 정수장 포함, 로그는 저격수처럼 조준점 · 연구소·미궁 지도 그림 · 저격 스캐브 자리 보강 + **조회 키를 게임에도 전달**일 때 읽으면 시세·못 읽으면 지도가 뜨고, 카드가 '조회 중…'에 멈추던 문제 수정 + 같은 이름의 거래 불가 변형이 시세를 가리던 문제 수정 + 카드 블록 **표시 순서** 설정(피드백 #51) + 설정 패널 재편·아이콘 통일·최소화 버튼 + **조용한 자동 업데이트**(새 버전을 받아 두고 앱 끌 때 설치, 설정에서 끔) + 시세 서버 장애 대비 2차 출처 + 사이트 연동이 앱의 퀘스트 서버(PVE 등)를 따름
- **v1.2.5** — **시즌 캐릭터 지원 + 퀘스트 동기화 대수술**: 설정 → 게임 모드 → **시즌**을 고르면 시즌(KORD BREACH) 시세·교환·제작·은신처 정보가 나오고 시즌 퀘스트 진행도도 따로 동기화합니다 (피드백 반영) + **PVE 프레스티지 자동 인식** — 프레스티지하면 그 시점부터 퀘스트 기록을 알아서 새로 셉니다(와이프 리셋 불필요) + **PVE 퀘스트가 PVP로 기록되던 문제 수정** (오버레이를 게임보다 먼저 켜 두면 그 세션의 퀘스트가 PVP로 들어가던 버그) + 게임을 끄지 않고 캐릭터를 바꿔도 PVE·시즌·PVP 기록이 섞이지 않음 + **탄약 비교표 복구** (시세 서버 장애 중 비어 있던 문제, 피드백 2건) + **교환에 필요한 개수(×N)**와 **이 아이템이 재료인 제작** 패널 (피드백 반영) + 카드에서 은신처·퀘스트 줄을 **눌러 달성 표시** + 설정 '직전 거래 강조'·'서비스 상태' 페이지 + 일부 아이템 오인식 수정 (AK-74N이 AKS-74N으로 잡히던 문제, PP-9 Klin 탄약표)
- **v1.2.4** — **장애 중에도 퀘스트·교환·제작·은신처 정보 복구**: 시세 원본(tarkov.dev)이 다운되면 v1.2.3은 시세만 보여줬는데, 이제 대체 데이터 소스에서 **퀘스트·교환(바터)·제작·은신처 정보까지 전부** 가져옵니다 ("어느 퀘스트에 필요한지 안 뜬다" 피드백 반영) + **📖 위키 링크 버튼** (아이템 이름 옆, 요청 2건 반영) + 익명 통계 전송 방식 개선 (전송 실패 시에도 유실되지 않고 재시도 — 사용자 체감 변화 없음)
- **v1.2.3** — **시세 서버 장애 대응 (긴급)**: 시세 원본인 tarkov.dev의 GraphQL API가 다운되면(2026년 7월 다일간 장애) 시세 조회가 전부 실패하던 문제에 대응 — 자동으로 대체 데이터 소스(json.tarkov.dev)로 우회해 **플리·상인 시세 조회를 복구**합니다. 장애 중에는 바터·퀘스트·제작·은신처 정보가 일부 표시되지 않을 수 있으며(시세·상인가는 정상), tarkov.dev가 복구되면 **자동으로 전체 기능이 돌아옵니다**.
- **v1.2.2** — **동명 아이템 오매칭 수정** (피드백): MP9처럼 이름이 겹치는 아이템을 조회하면 소음기·개머리판 등 부속이 대신 뜨던 문제 수정 (이름 충돌 시 총기를 우선 매칭) + **멀티모니터 hover 수정** (피드백): 배율(DPI)이 서로 다른 듀얼·멀티 모니터에서 오버레이 카드 위에 마우스를 올렸을 때 클릭 투과(hover) 판정 경계가 어긋나던 문제 수정 + **백그라운드 통신 추가 감소** (익명 통계 전송 주기 조정 — 사용자 체감 변화 없이 서버 리소스 절약)
- **v1.2.1** — **와이프 리셋** (설정 → 퀘스트 동기화): 타르코프 와이프·시즌 시작으로 인게임 퀘스트가 초기화됐을 때, 이 시점 이전의 옛 로그 기록을 무시하고 새로 동기화 — 지난 시즌 완료 표시가 되살아나던 문제 해결. 실수로 눌러도 '수동 동기화'로 복구 + **시즌 세션 가드** (7월 시즌제 대비 — 새 게임 모드의 퀘스트 이벤트가 영구 PVP 진행도를 오염시키지 않게 차단) + **가방 꽉 찼을 때 조회 수정** (인벤토리가 가득 차 "공간 부족 (아이템명)"이 화면에 뜰 때도 아이템 이름을 인식해 시세 조회) + **조회 속도 대폭 개선** (인식 실패 문자열마다 돌던 불필요한 네트워크 재확인을 제거 — 실측 동일 조회 2.6초 → 0.5초, 신규 아이템 인식력은 유지)
- **v1.2.0** — **러시아어 지원(베타)**: 러시아어 UI + 키릴 아이템명 OCR (러시아어 게임 클라이언트 대응, 설정 → 언어에서 전환 — 베타라 피드백 환영!) + **인식 정확도 개선** (캡처 박스에 인벤토리 아이콘 여러 개가 잡힐 때 이웃 아이템 대신 커서 아래 아이템을 우선 선택 — 상인 거래창의 짧은 탄약명 오독도 감소) + **툴팁 위치·듀얼모니터 개선** + **통계 정확도** (재설치해도 같은 PC는 한 명으로 집계 — 개인정보 수집은 여전히 없음) + **텔레메트리 배칭** (백그라운드 네트워크 호출 감소) + 인앱 공지 러시아어 표시
- **v1.1.4** — **사용자 피드백 5건 반영**: **퀘스트 잠금 바터 표시** (특정 퀘스트를 깨야 풀리는 교환이 그냥 가능한 것처럼 보이던 문제 — 이제 🔒 퀘스트명 배지로 표시되고, 퀘스트 트래커 연동 시 완료한 퀘스트는 초록색 ✓로 바뀜) + **은신처 제작 미리보기** (시설 레벨이 모자라 아직 못 하는 제작도 흐리게 + "Lv N 필요" 배지로 계속 보여줘 미래 계획 가능) + **풀네임 호버 툴팁** (6B5-16, MBSS 같은 약칭에 마우스를 올리면 전체 이름 표시 — 메인 카드·교환·제작·탄약표 전부) + **탄약 팩 하이라이트** (M855A1 박스 등 포장 탄약을 조회하면 탄약표에서 그 탄이 어느 행인지 표시) + **거래창 OCR 정확도 개선** (아이템 이름 아래 가격(₽)·"구매 불가" 문구가 같이 잡혀 조회를 망치던 것을 자동으로 걸러냄) + **호버 중 카드 유지** (마우스를 카드에 올려놨는데 자동 숨김이 카드를 닫아버리던 버그 수정 — 커서가 떠난 뒤에만 숨김 카운트다운 시작) + 설정의 은신처 레벨 섹션 기본 펼침
- **v1.1.3** — **포커스 강탈 핫픽스** (카드가 자동 숨김된 뒤 단축키로 다시 뜰 때 게임의 키보드 포커스를 가져가 ESC·Tab이 게임이 아닌 오버레이로 가던 문제 수정 — 인벤이 안 닫혀 레이드 중 위험했음. 이제 오버레이는 게임 위에 그대로 보이되 포커스는 게임에 남고, 오버레이를 클릭하면 정상 활성화돼 설정·입력은 그대로) + 익명 통계에 **단축키 설정**(기본 F2 / 변경 / 마우스)·**등록 실패** 추가 — "F2 한 번도 안 누른" 유저가 사실 단축키를 바꾼 건지 진단용 (검색어·화면은 여전히 수집 안 함)
- **v1.1.2** — **창 고정 📌** (오버레이 위치 잠금 — 레이드 중 실수로 카드가 끌리는 것 방지) + **자동 숨김 토글** (카드 자동 숨김을 끄고 항상 표시 가능) + **배경만 투명** (글자는 선명하게 두고 카드 배경 투명도만 조절) + **하이드아웃 FiR 뱃지** (업그레이드 재료의 '레이드에서 발견' 필요 여부 표시) + **설치 용량 절반** (불필요 라이브러리 제거 — 포터블은 기존 폴더 삭제 후 새로 풀기 권장) + **조회 안정성 강화** (캡처가 빗나가면 자동으로 영역을 넓혀 재시도, 간헐적 "Failed to fetch" 자동 재시도 + 사이드카 자동 복구, 0↔O·5↔S 같은 OCR 혼동 글자 정밀 매칭, F2 연타 시 중복 OCR 제거) + **로컬 API 보안 강화** (앱 자신만 접근 가능) + 영어 UI 마우스 단축키 한글 표기 수정
- **v1.1.1** — **중복 실행 방지** (이미 켜져 있으면 새 창 안 띄우고 기존 창을 앞으로 — 트레이 아이콘 쌓이던 문제 해결) + **F2가 게임 안에서 안 먹힐 때 '관리자로 재실행' 버튼** (타르코프가 관리자 권한이라 생기던 UIPI 키 차단을 원클릭 해결) + **업데이트 진행 안내 개선** ("프로그램 종료 후 셋업 다운로드·실행" 팝업 + 진행 메시지로 "멈춘 건지" 헷갈림 해소) + **서버 공지** (앱 재배포 없이 인앱 공지 전달) + 익명 통계에 **권한(관리자 여부)·인식실패 유형**(empty/junk/no_match) 추가 — 원인 진단용, 검색어·화면은 수집 안 함
- **v1.1.0** — **인앱 피드백** (메일 대신 앱에서 바로 전송, **스크린샷 첨부** 가능) + **카드 크기 드래그 조절** (우측 하단 모서리로 너비·높이, 설정 패널 높이까지 한 핸들로 통합) + **거래 불가 아이템 명확 표시** (신규 퀘스트 키카드 등 플리·상인 시세 없는 아이템을 "거래 불가"로 안내 — Icebreaker 신규 아이템 대응) + **땅바닥 아이템 인식 정확도 개선** (인벤토리용 배경 필터가 땅바닥 라벨을 버리던 문제 수정) + **신규 탄약 caliber 자동 대응** (수동 추가 없이 새 caliber 자동 포맷) + **후원 안내 개선** + **익명 사용 통계** (opt-out, 설정에서 끄기 — 패치 후 신규 아이템 이슈 조기 감지용) + 닫기 시 트레이로 (트레이 우클릭 → 종료)
- **v1.0.11** — **캡처 영역 설정 모달화** (청록 십자선이 마우스 기준점 표시, 슬라이더 미세 조정 가능) + **듀얼 모니터 복구** (오버레이가 분리된 모니터에 있어 안 보일 때 자동으로 주 모니터로 스냅 + 트레이 메뉴 '창 위치 복구') + **OCR 정확도 강화**: 옆 아이콘 텍스트(RatCola 등)가 같이 잡혀도 fragment 다중 후보 + best-match 점수로 의도한 아이템 선택, 짧은 fragment가 긴 카탈로그명 가로채는 케이스 차단, 캡처 박스보다 긴 아이템명도 prefix 매칭으로 식별 + **탄박스도 탄약 매트릭스 자동 표시** (탄약 팩 호버 시 같은 caliber 비교표) + **쇄빙선(0.16) 신규 caliber 지원** (.308 ME / 9.3x64 표시명 추가) + lookup 속도 미세 최적화
- **v1.0.10** — **자동 업데이트** (설정 켜두면 새 버전 알림 → '지금 설치' 한 번으로 완료) + **은신처 레벨 설정** (설정에서 현재 업그레이드 레벨 직접 입력 → 완료한 시설은 카드에서 자동 흐리게/취소선 표시) + **퀘스트 진행도 PVP/PVE 서버별 분리** + 퀘스트 동기화 수동 폴더 선택 버튼 + 퀘스트 표시 모드 드롭다운
- **v1.0.9** — 인스톨러가 실행 중인 오버레이를 자동 종료(업데이트 시 충돌 없음) + **게임 언어 분리 설정** (UI는 한국어인데 영문판 게임 하시는 분들을 위해 게임 클라이언트 언어를 따로 지정 가능) + 퀘스트 동기화 라벨 명확화
- **v1.0.8** — QHD/4K 해상도 자동 스케일링 + 캡처 영역 **라이브 미리보기** (빨간/노란 박스가 커서 따라다님) + 슬라이더 + 텍스트 편집 UI + 설정 패널 드래그 리사이즈 + 정크 OCR 빠른 차단 (2분 멈춤 → 1초 내) + 디자인 토큰 통일 (회색 톤 가독성 ↑, 한글 폰트 명시)
- **v1.0.7** — 탄약 매트릭스 패널(무기/탄약 캡처 시 같은 구경 비교표 자동 표시) + 땅바닥 아이템 캡처 fallback + shortName 영문 약자 매칭 + 루팅 등급 D/C/B/A/S 뱃지 + 1×1 아이템도 칸성비/등급 표시 + 관리자 권한 경고 배너
- **v1.0.6** — 퀘스트 트래커 라이브 EFT(BSG 런처) 인식 픽스 + 시세 카드에 "하이드아웃 업그레이드 재료" 패널 추가 (어떤 시설 Lv N에 몇 개 필요한지)
- **v1.0.5** — 퀘스트 자동 동기화 (EFT 게임 로그 직접 파싱) + 포터블 README 인코딩 픽스 + 전체화면 FAQ 보강
- **v1.0.4** — 카드 자동 숨김 시 스크롤바 잔존 / X 종료 후 F2 안 됨 / 트레이 알림 매번 떠서 거슬림 등 UX 버그 픽스 묶음
- **v1.0.3** — 게임모드 표기 'PVP (일반)' → 'PVP' 단순화 + README 정리
- **v1.0.2** — 후원 패널에 PayPal 탭 추가 (해외 유저용)
- **v1.0.1** — 폰트 크기 변경 시 카드 잘리던 문제 픽스, 폰트 12-20px 범위 + 저작권 표시
- **v1.0.0** — 정식 출시 (커뮤니티 배포 시작)

전체 변경 내역: [Releases 페이지](https://github.com/pado8/tarkov-price-overlay-releases/releases)

---

## 💝 후원

개발이 도움 되셨다면 후원 부탁드립니다. 앱의 설정 → 후원하기에서 두 가지 방법 중 선택할 수 있어요:

- **카카오페이** (한국)
- **PayPal** — [paypal.me/tarkovoverlay](https://paypal.me/tarkovoverlay) (해외)

---

## 🤝 기여 / 빌드

- 코드: [github.com/pado8/tarkov-price-overlay](https://github.com/pado8/tarkov-price-overlay)
- 이슈 / 버그 / 기능 제안: [Issues 탭](https://github.com/pado8/tarkov-price-overlay/issues)
- PR 환영합니다. 큰 변경은 먼저 Issue로 논의해주세요
- 직접 빌드: [`BUILD.md`](BUILD.md) 참조 (개발 환경 + 빌드 명령)

번역 / 다국어 기여도 환영 — 현재 한국어/영어 지원, 다른 언어는 [`src/i18n.ts`](src/i18n.ts) 참고.

---

## 📜 라이선스 / 면책

- **라이선스: [MIT](LICENSE)** — 자유롭게 사용/수정/배포 가능 (저작권 표시 유지 의무)
- 가격 데이터: [tarkov.dev](https://tarkov.dev) (커뮤니티 운영 EFT DB)
- 쓰고 있는 제3자 자료의 라이선스 고지(MIT 원문 등): [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt) — 설치본·포터블에도 같이 들어 있음
- 본 도구는 비공식 도구이며 **Battlestate Games와 무관**합니다
- *Escape from Tarkov* 및 관련 자산은 Battlestate Games Limited의 상표/저작권입니다
- © 2026 pado

---

## 🛠️ 기술 스택 (개발자용)

> 비슷한 EFT OCR 도구 만드시려는 분들을 위한 참고. 이 섹션은 비공개 레포 README에만 있음.

**프론트엔드 / 윈도우 / 트레이**
- [Tauri 2](https://tauri.app) + React 19 + TypeScript
- 투명 보더리스 윈도우, 항상 위, 시스템 트레이 처리까지 다 됨
- Electron 대비 빌드 사이즈 훨씬 작고 메모리 적게 먹음

**핵심 로직 (Python 사이드카)**
- [FastAPI](https://fastapi.tiangolo.com) (`127.0.0.1:8765`) — 로컬 HTTP 서버
- [mss](https://python-mss.readthedocs.io) — 화면 캡처 (BitBlt 기반, 빠르고 가벼움)
- [EasyOCR](https://github.com/JaidedAI/EasyOCR) (ko + en 동시) — 영문/한글 혼합 아이템명 잘 잡힘
- `requests` — [tarkov.dev](https://tarkov.dev) GraphQL API 호출
- Tauri sidecar 패턴으로 spawn, 앱 종료 시 자동 kill

**가격 데이터**
- [tarkov.dev](https://tarkov.dev) GraphQL API (무료, 무인증, 커뮤니티 운영)
- 백그라운드 캐시 + fuzzy 매칭 (`difflib`)으로 OCR 오인식 자동 보정

**빌드 / 배포**
- PyInstaller `--onedir`로 Python 사이드카 패키징
- Tauri bundler가 NSIS 인스톨러로 묶어줌
- 산출물: ~310MB 인스톨러 + ~450MB 포터블 ZIP

### 비슷한 도구 만들 때 미리 알면 좋은 함정들

1. **듀얼 모니터 + DPI 배율 좌표계**
   WinAPI `GetCursorPos` + Per-monitor DPI awareness 안 맞춰주면 4K/125% 환경에서 좌표 어긋남. `mss.monitors` 좌표계와 클램프 필요.

2. **PyInstaller + torch 호환성**
   torch 2.11+cpu는 frozen 환경에서 `c10.dll` 초기화 실패 (`WinError 1114`). **2.7.1+cpu**로 핀하면 정상.

3. **EasyOCR 모델 첫 로드 비용**
   모델 다운로드 + 워밍업 1~5분 걸려서 FastAPI lifespan에 미리 로드 권장.

4. **한글 OCR 정확도**
   짧은 영숫자(`FP-100` 같은 거)는 한글 OCR이 자주 헷갈림. fuzzy 매칭(cutoff 0.6)으로 보정 + 사용자 직접 교정 매핑 저장 기능 같이 두면 좋음.

5. **게임 위 click-through**
   단순 `alwaysOnTop`만으론 클릭이 카드에 막힘. 카드 영역 위에 있을 때만 클릭 캡처, 그 외엔 `setIgnoreCursorEvents(true)`로 통과시키는 region-based pass-through 처리 필요.

6. **BattlEye 안전 가이드**
   메모리 read/write, DLL 인젝션, 윈도우 후킹은 100% 탐지 → 밴. **화면 캡처 + OCR + 표준 글로벌 단축키**까지가 안전 영역.

---
---

<a id="english"></a>

# Tarkov Price Overlay — English Guide

> **Hover an item in Tarkov, press F2** — instantly see flea market prices, trader prices, barters, crafts, and quest requirements as a transparent overlay on top of the game.

**[⬇ Download Latest](https://github.com/pado8/tarkov-price-overlay-releases/releases/latest)** · Free · Windows

---

## 📸 In Action

### Side-by-side map position

In **Settings → Map**, enable **Side-by-side map** and choose **Map side → Left / Right**. The choice is saved on this PC. Existing installations keep the map on the right by default. Portrait monitors keep the price card above the map. The window resize handle stays at the bottom-right corner in either landscape layout.

In the inventory, hover an item and press F2 once its name tooltip appears; for loose loot in raid, press F2 as soon as you look at it — the card appears in about a second.

![Main lookup card](assets/screenshots/en/01-main-lookup.png)

Flea current/24h range/last trade · top trader price · barters (both directions) · hideout crafts · **quest requirements** all in one card. Weight efficiency (₽/kg) and per-slot price (₽/slot) auto-calculated.

---

## ✨ Who is this for?

- Tired of alt-tabbing to wiki/price sites every time you pick up loot
- Want to instantly judge whether a found item is worth selling
- Need to know if an item is used in hideout / quest before vendoring it
- Want barter/craft material values at a glance

---

## 🚀 Features

| Feature | Description |
|---|---|
| **One-key lookup** | Hover, press F2, see prices in ~1 second |
| **🗺️ Map** | One press of the game's screenshot key → extracts, transits, quest objectives, boss zones and story objectives with direction & distance from you. Side-by-side mode puts price cards next to the full map (no game memory read) |
| **Flea market** | Current price · 24h range · last trade · ₽/slot |
| **Trader info** | Best trader price · buy-from vendors · required trader level |
| **Barter** | Both directions — barters that produce / consume this item |
| **Hideout crafts** | Recipes that use this item as an ingredient |
| **Hideout upgrade reqs** | Which station / level upgrade needs this item, and how many |
| **Quest info** | Required quests · quantity · FiR status · auto-sync your own progress |
| **History** | Last 15 lookups auto-saved, click to re-query |
| **PVP / PVE** | Separate price data per game mode |
| **Weight efficiency** | ₽/kg conversion to compare carry value |
| **KO / EN / RU** | Switch UI language instantly (Korean · English · Russian beta) |
| **📖 Wiki link** | Open the item's wiki page straight from the card |
| **Outage resilience** | If tarkov.dev goes down, it fails over to a backup source and keeps working |
| **Auto-update** | In-app update banner → one-click install when a new version is out (toggle in settings) |
| **Transparent overlay** | Always-on-top, auto-hide, freely draggable |

---

## 🛡️ Safety (about ban risk)

The biggest concern in the Tarkov community, so to be straight with you:

This program uses **screen capture + OCR (text recognition) only**.

- ❌ Does **NOT** read/write game process memory
- ❌ Does **NOT** inject DLLs
- ❌ Does **NOT** hook the game window or use low-level keyboard hooks
- ❌ Does **NOT** modify any game files
- ✅ Uses standard Win32 desktop capture (BitBlt) + a transparent topmost window + `RegisterHotKey` (OS-level hotkey)
- 🗺️ Map: reads only the coordinates the game writes into screenshot file names, the map-loading lines of the game's `application` log and the quest-condition warning lines of the `output` log (to infer story chapter progress) — all on this PC. Screenshots (images) are never sent; the anonymous stats get the number of map opens, raid counts per map/mode counted from the log, the game build number and the public IDs of quests missing from the data. Coordinates are sent only as **map data** (part of the anonymous usage stats from v1.4.0): a PC that sends stats also sends only the map/position/facing numbers from screenshot file names, about once a day under a random anonymous ID (no images, dates, times or install ID). Code: `python-core/map_share.py`.

Technically this is **the same category as YouTube screen recorders or Discord screen sharing**. It is fundamentally different from memory hacks, ESP, or aimbots.

That said, **this tool is not officially sanctioned by BSG/BattlEye**. Their policy can change, so use is at your own risk. No bans have been reported for similar OCR-based overlay tools to date, but no one can guarantee 100% safety.

---

## 📦 Download

Grab one from **[Releases](https://github.com/pado8/tarkov-price-overlay-releases/releases/latest)**:

- **Installer** (`*-x64-setup.exe`) — recommended
- **Portable** (`*-portable.zip`) — extract and run `tarkov-price-overlay.exe`

> ⚠️ **Windows SmartScreen warning**
> Click "More info" → "Run anyway". The executable is unsigned (cost reasons), but contains no malware.

---

## 🎯 How to Use

### 1. First launch

- Runs in the **system tray** (bottom-right)
- **First launch downloads the OCR model** (1–5 min, one-time)

### 2. In-game

1. Make the item name visible on screen (hover inventory, aim at ground item, etc.)
2. Press **F2**
3. Overlay card appears with prices

### 3. Recent lookups — click the 🕒 icon

Want to recheck something you just looked up? Click 🕒 in the card header to see the last 15 lookups; click any entry to re-query.

![History panel](assets/screenshots/en/02-history.png)


### 3-4. Map — one press of the screenshot key, a map from where you stand

Press the game's **screenshot key (PrtScn by default)** and the map shows extracts, transits, active quest objectives, boss zones and main-story chapter objectives with **direction, distance and floor difference** from your position. The position updates only when you take a screenshot; the app reads only the **coordinates the game writes into the screenshot file name** and the game's text logs (never game memory).

- Settings → Map → **'Show map when you take a screenshot'**: the map pops up on every screenshot
- Settings → **'Side-by-side map'**: fills the current monitor with price cards on the left and the full map on the right (or takes over a second monitor)
- Turn on **'Pass the lookup key to the game too'** and set the game's screenshot key to the same key: one press looks up prices and refreshes the map. A read shows prices; a miss (outside the inventory) shows the map
- The **door a looked-up key opens** on the current map is marked too
- Game screenshots are 5–7 MB each, so **'Auto-clean map screenshots'** moves only the ones with coordinates to the Recycle Bin, oldest first

![Map](assets/screenshots/en/07-map.png)

![Side-by-side map mode](assets/screenshots/en/08-wide.png)

Map images: [tarkov.dev SVG](https://github.com/the-hideout/tarkov-dev-svg-maps) (CC BY-NC-SA 4.0) · tile maps: The Lab & The Labyrinth © Tarkov.dev, Icebreaker © TarkovBOT.eu · game data, coordinates and item images: [tarkov.dev](https://tarkov.dev) · story objective coordinates: szepiz/tarkov-quest-data (CC0) · some data (uses of untradeable items, example builds): [Escape from Tarkov Wiki](https://escapefromtarkov.fandom.com) (CC BY-NC-SA) · open-source notices (MIT texts): [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt)

### 4. If recognition is off

Adjust the **capture region** in settings — make sure only the item name text falls inside the capture box.

| Setting | Default | Meaning |
|---|---|---|
| X offset | `10` | Horizontal start from cursor (px) |
| Y offset | `-75` | Vertical start from cursor (px) |
| Width | `300` | Capture area width |
| Height | `70` | Capture area height |

### 5. Move the overlay

Drag any blank area of the card to reposition. Position is auto-saved.

---

## ⚙️ Settings & Customization

Click the gear (⚙) icon to open settings.

![Settings panel](assets/screenshots/en/03-settings.png)

| Setting | Description |
|---|---|
| Language | Korean / English / Russian (beta) |
| Game mode | PVP / PVE (price data is separated) |
| Hotkey | Lookup hotkey (default `F2`) |
| Toggle card hotkey | Show/hide overlay (default `Shift+F2`) |
| Sound notification | Ding on lookup complete |
| Hide delay | Auto-hide delay (1–60 seconds) |
| Font size | 12px – 20px |
| Display items | Toggle each section: 24h range, last trade, weight/efficiency, buy from, barters, crafts, hideout upgrade reqs, quests |
| Panels open by default | Expand barter/craft/quest panels on first render |
| Auto update check | Check for new versions on startup |
| Advanced mode | OCR correction editor (`misread → correct name` mappings) |

Turn everything off → minimal card showing just price. Turn everything on → rich card like the first screenshot. Tune to your playstyle.

---

## ❓ FAQ

**Q. What is this?**
A. A Windows overlay that shows Escape from Tarkov item prices without alt-tabbing. Hover an item in game, press F2, and a translucent card appears over the game with flea market price, the best trader to sell to and where to buy, barters in both directions, hideout crafts and upgrade requirements, and which quests need the item plus your own progress.

**Q. Is it free?**
A. Yes, it's free. It's MIT open source — you can review the full code on GitHub and build it yourself.

**Q. Does it really work in-game? No alt-tabbing?**
A. Yes, it draws as a transparent overlay on top of the game. Set Tarkov's graphics to **borderless fullscreen** (exclusive fullscreen makes Windows block every overlay) and run the app **as administrator** so the hotkey reaches the game.

**Q. Where does the price data come from? What if that server goes down?**
A. From tarkov.dev, a community-run public API. No game memory and no account data are used. If it has an outage, the app switches to a backup data source automatically and keeps working.

**Q. Which languages are supported?**
A. Korean, English and Russian (beta). Item recognition reads your game client's language, so set the app's language to match the game.


**Q. Nothing happens when I press F2.**
A. The OCR model may still be downloading on first launch (up to 5 min). If it still fails, re-register the hotkey in Settings. Another program might be holding F2 — try a different key.

**Q. F2 works on desktop but does nothing inside Tarkov.**
A. Privilege mismatch. Tarkov runs as **administrator** (BattlEye requires it), but this app runs as a normal user. Windows UIPI (User Interface Privilege Isolation) blocks key delivery to lower-privilege processes while a higher-privilege window has focus.

**Fix**: Right-click `tarkov-price-overlay.exe` (or its shortcut) → **"Run as administrator"**. To avoid clicking through this every launch, set the shortcut's Properties → Compatibility → "Run this program as an administrator".

If you're in **Exclusive Fullscreen**, switch Tarkov's graphics setting to **"Borderless Fullscreen"** as well — exclusive fullscreen blocks every overlay tool at the OS level, regardless of privilege.

**Q. Wrong item name or "no match" result.**
A. See "capture region" above. Tune X/Y offset so only the item name is inside the capture box.

**Q. Same item keeps getting misread.**
A. Settings → enable **Advanced mode** → save a `misread → correct name` mapping. Auto-applied next time.

**Q. PVE prices look wrong.**
A. Switch **Game mode** to PVE in Settings.

**Q. Dual monitor / 4K / 125% scaling — coordinates are off.**
A. Per-monitor DPI is handled. If still off, fine-tune capture X/Y offset.

**Q. SmartScreen / antivirus flags it.**
A. Unsigned executable. Click "More info → Run anyway". See "Safety" section for technical details.

**Q. Will I get banned?**
A. See "Safety" section above. Screen capture + OCR is fundamentally different from memory hacks/ESP. That said, BSG has not officially sanctioned this tool, so use at your own risk.

**Q. Where does the X button go?**
A. Hides to the system tray. Press F2 or click the tray icon to bring it back. Right-click the tray icon → Exit to fully quit.

**Q. Bug reports / feedback?**
A. Open a [GitHub Issue](https://github.com/pado8/tarkov-price-overlay-releases/issues) or email floe9235@gmail.com.

---

## 📜 Changelog (recent)

- **v1.4.5** — **Fixed the map lagging by seconds in long game sessions** (with story 'Auto' on) + **condition tags after extract names** ((GPS), (no bag), (Strength7), (UN·€150), (lever) — visible without clicking) + **click an extract to see its fee or required item** + **more Season 2 extract requirements** (Customs Trailer Park GPS · Interchange Exit to Railway Strength 7 and Roadside Pipeline backpack rule · Ground Zero Endurance 5 · Shoreline Tunnel Intellect 7 · UN extracts on Streets and Lighthouse · late-opening extracts; rows not confirmed first-hand are marked 'unconfirmed') + **fixed nothing showing when a key was clicked** (64 keys found only at mixed key spots · shows which map when the current one has none)
- **v1.4.6** — **Building entrances** (yellow bars where you can enter buildings on the ground level, 10 maps) + **UNTAR zones** (season mode — blockade zones, checkpoints, barriers, supply crates, 7 maps) + **add repeatable tasks (daily/weekly) by hand** (shown in the map list and on the price card, cleared when finished) + **pick a map and view it without a screenshot** (side-by-side and minimap) + **more Season 2 tasks** (four stash spots of [UNTAR Control] Lay the Cable · four more can be added by hand · objectives without location data show as text) + **fixed buttons on the right and bottom of the card not responding** (PCs where the screen is drawn larger than the monitor scale) + **fixed the side-by-side window returning to the original monitor after a restart** + pinned keys show where they spawn
- **v1.4.7** — **more Season 2 tasks, moved to the game's own numbers** (including the report location for [UNTAR Control] Rerouting...) + **Season 2 extract requirements** (Shoreline Path to Lighthouse GPS and Climber's Trail Paracord + Red Rebel, Lighthouse UN Road to Reserve V-Ex and more) + **62 battle pass document spots** (Season 2) + **374 containers that were missing from the maps** (Interchange 139 · Lighthouse 135 · Shoreline 48 · Woods 25 · Customs 20 and more, 8 maps) + **bigger map on vertical monitors** (the map uses the space a short list leaves · 'fill this monitor' button on the separate map window) + **automatic price mode** (follows the game mode you play, with undo and an off switch) + **tasks only your party members are doing on your map** and a collapsible party panel + **more tasks, moved to the game's own numbers** (including the report location for [UNTAR Control] Rerouting...) + task markers drawn on top · fixed the empty map list on newly installed PCs
- **v1.4.8** — **Fixed Season 2 vehicle extracts showing twice** + **Season 2 task list cleaned up** (12 new tasks and the Christmas tasks added, 16 removed from the game dropped · In and Out accept/finish picked up · scouting spots for the Lighthouse BTR driver task) + **Season 2 bosses, blocked co-op extracts and BTR** + **fixed trader prices showing as flea prices while the season flea market is closed** + battle pass documents on the minimap + **look up a key to see if a task needs it** (opens a door or handed over) + **fixed a different round with a similar name being shown** + **auto lookup no longer repeats on the same item** + corrected six extracts that do not need a flare + guide and 'Done' buttons on tasks clicked on the map + lock icon on crafts and trader offers that need a task + about 13% less memory
- **v1.4.4** — **Season 2 (game 1.4.0.0) support**: on the season-mode map, **click an extract to see its season requirement** ('Not hostile to UN Force' on 9 extracts across Customs, Woods, Interchange, Shoreline and Ground Zero · the backpack rule at Meat Truck Hatch on Ground Zero · the backpack rule at the northern UN extract and the GPS item requirement at Outskirts on Woods) + **scav extracts opened to PMCs for the raid show on the PMC map** + **click the map name to pick another map** + the new map End of the Line is recognised by name (no map image yet) + the card now says so while the season flea market is still closed + last season's season-mode quest progress is not carried into a new season · 2 Season 2 Peacekeeper quests + extracts renamed in game 1.4.0.0 are recognised + fixed a downloaded update not installing on PCs where the game is started first
- **v1.4.3** — **Map in its own window + pin where a key spawns + season-mode map**: **show the map in a separate window** (price card over the game, full map on another monitor · Settings › Map) + **click a 🔑 key in the quest list to pin where it spawns** on the map + **the season-mode map reads season data** (season-only extracts, new bosses) + wider map view + turning off 'Always on top' + 'not required' mark for quest keys + Ground Zero mine spots + **roll back to the previous version** and staged rollout + 14 UI / engine fixes
- **v1.4.2** — **Fixes for things that broke in v1.4.1**: **where a key can spawn** when you look it up, **pinning key spots 📌 on the map** and **party quest sharing** did not work in v1.4.1 + removed two lines shown by mistake in Settings › Lookup
- **v1.4.1** — **Quest keys marked automatically + 48 missing quests + BTR departure sync + first-run language**: keys needed by your active quests are **marked as 'my key' automatically** (cleared when the quest is done · keys you turn off are remembered separately for PVP and PVE) + **48 missing quests** (17 plus Forklift Certified and Capacity Check come in from the log automatically, the rest via 'Add quests yourself') + **estimated BTR position synced to the departure signal in the game log** + **the first-run UI language follows Windows** (PCs already using the app keep their setting) + fewer wrong lookups + boss chances per PvE / PvP · Korean extract names match the game · Russian / Chinese extract names use the game's translations + version check inside the update signature + fixes: stuck hotkey recording leaving F2 dead · app closing on UAC 'No' · a failed update check showing 'up to date' · engine not starting with a corrupted quest state file · half-written quest notifications being missed · raid clock running after the raid, and more
- **v1.4.0** — **Raid clock + estimated BTR position + switches**: **raid time left** at the top right of the map (read from the game log, so it is right even when you join a Scav raid late · red under 10 min · big map, side-by-side and minimap) + **estimated BTR position** on Streets, Woods and Lighthouse (one BTR per raid — the app cannot tell which of its 4 routes it takes, so each candidate spot is shown as 'Guess 1–4'; click for stopped / leaves in / margin · checked against game logs) + a **'Switches' map layer** (power, levers, buttons and trap switches; switches that open an extract show '→ extract') + **change map right from the minimap** (also in the separate minimap window) + **'Add quests manually'** (search all unfinished quests and add them as in progress) + server-maintenance notices starting with 🛠 pop up for 10 s at launch + fixes: extracts and switches inside boss/cultist zones could not be clicked · the card was cut off when returning from the minimap · transit labels vanished first when zooming out · clearer guidance and diagnostics for PCs whose engine crashes on an unsupported CPU instruction + map data sharing merged into the anonymous usage stats (PCs that turned map data sharing off in earlier versions do not send it)
- **v1.3.9** — **Where keys spawn + Battle Pass documents + party map picks + tidier settings**: looking up a key now shows **where it can spawn loose** (spots on the current map and the nearest distance, or counts per map) on the card and as teal dots on the map, pin it with 📌 + a **'Battle Pass documents' map layer** (216 spots where documents have appeared, 11 maps) + the **loot container layer** is back (filter by kind) + mark quest objectives **'Done'** + party members share their active quests for a **'good maps to play together'** pick + minimap **hold-to-hide key and on/off key**, default minimap zoom 120 m + 'Distance · Direction · Height' labels on the map list + looking up a Gunsmith weapon shows a **'Gunsmith weapon' block** + ammo matrix for weapon presets too + lookups from the 'No free space' banner when your bag is full + fixed trade-screen prices glued to the name **matching an expensive preset** + fixed shared extracts disappearing in Scav raids + settings **reorganized into 6 tabs** (help behind ⓘ, rarely used options under 'Advanced') + 44 Korean quest names now match the game + BTR stop names stay in the game's English + PCs where the engine crashes on an unsupported CPU instruction restart it in **safe CPU mode** + security hardening (engine input checks, DevTools off in release builds, library updates) + privacy notes now match what is actually sent
- **v1.3.8** — **Maps lower themselves when the raid ends + corrected quest spots + season-ready**: the **minimap hides and the side-by-side window lowers** when a raid ends (back on the next raid's loading) + **one screenshot of the extract list (O twice) shows only your extracts** + **quest spots corrected across all maps** (positions and heights, 'move to area' objectives, all candidate spots shown, 10 quest key fixes) + **auto lookup** (price card when an item name tooltip appears, no F2 — turn it on in Settings › Hotkeys, with a toggle hotkey) + hint for unexamined items and lookups from reordered or half-read names + **ready for the season end and the new season** (quest resets and prestige detected automatically, 'switch mode' hint when season prices are unavailable, stalled market prices flagged) + **hazard zones cleaned up** (out-of-map sniper zones, minefields and danger boxes as one non-overlapping red area) + **boss and cultist zones** (hand-corrected, PVE bosses and chances, per-floor boss zones, cultists marked 'night raids only' on Factory and 'level 21+ raids only' on Ground Zero) + 'BTR stops' chip · map floor hotkey · per-map zoom memory · variants of the same map removed from the map picker
- **v1.3.7** — **Cleaner map + more accurate quests and story**: fixed the **price engine never starting** when another program (e.g. the Anki add-on AnkiConnect) uses port 8765 (now switches to 18765 / 28765 automatically) + fixed the map showing **'No in-progress quests found'** when your setting's game mode differs from the mode you actually play (while the game runs, quests follow the game log's mode) + price cards now say **'You seem to be playing PVE — Switch to PVE'** when the modes differ + fixed F2 on a spot with no tooltip **showing an unrelated item** + fixed **quest points drawn twice** on the map (objectives at the same spot are one point) + map labels, area names, floor tags and boss badges no longer cover each other + boss zones split per building, cultists shown separately, map-wide bosses at the map's top-left corner, 'Goons' naming + **better story progress** (no more lost steps or finished earlier steps shown again; steps without objective data are dimmed) + **mark quests as in progress yourself** on the map when the game log has no record of them + 'Wipe reset' is now **'Start quest progress over'** (also for prestige) + fixed slow PCs being counted as a failed engine start + map data sharing now skips hideout and menu screenshots + party, map data, backup and site-sync requests now carry an official-build check value (derived from the install ID, no new requests) + more anonymous stats (no new server requests)
- **v1.3.6** — **Crash fix + data backup**: fixed the app **closing by itself now and then** during play (a rare crash while several windows are in use) + fixed **F2 lookups doing nothing** after the app window was refreshed with F5 while focused (F5 / Ctrl+R refresh is now blocked in the app window) + **data backup**: back up your settings and progress (hideout, completed quests, faction, promos) from the guide site's 'My overlay data backup', and accept a restore in the confirmation window the app shows (a banner shows the result · restoring a backup from another PC also carries over its install ID) + **map text size** 80–200% ('Map text size' under the map — labels, area names and party names, minimap too · for 4K screens) + 'Setup check' and 'What this app reads' now live only at the top of Settings, not under the map + turned off hiding map targets based on story steps checked on the guide site + very old versions can be shown a one-line update notice + more anonymous stats (lookup failure kinds, abnormal exit count, etc. — no new server requests)
- **v1.3.5** — **Restock alert + steadier lookups**: **trader restock alert** (Settings, off by default — a Windows notification plus an on-screen banner n minutes before the traders you pick restock; trader chips show 🔔 on · 🔕 off) + click a **lever / power extract** to highlight the switches to flip, in order + better **My extracts only** (a screenshot taken after opening the extract list with O in game is read as the list right away, and quick consecutive screenshots are no longer skipped) + when the capture box misses, **the app finds the tooltip around the cursor, reads it and fits the box** (also with a shared screenshot key · a box you adjusted moves only after 5 misses in a row, with 'Undo' on the card) + fixed capture settings 'Reset' blocking auto-fit + card book button: keys open the guide's key page + the tour is down to 11 steps and asks whether to continue after your first lookup + a downloaded update is kept so it isn't downloaded again next launch + click the taskbar button to bring back a hidden card + the price engine no longer stays behind after a crash · waits if another program holds port 8765 + the admin-rights tip comes first when the lookup key never reaches the game + repeated empty reads point to the manual + map data sharing: removed the prompt at launch (only people who turned it on send, once a day) + the Raid prep button is removed for now because it differed from the guide site's 'Raid prep'
- **v1.3.4** — **Map display cleanup**: removed the loot containers layer and the nearby container count on locked doors. The key name and owned-key marking stay.
- **v1.3.3** — **More map info + window & map stability**: **loot containers** on the map (7 color-coded groups, toggle each) + click a locked door for **the key that opens it and nearby containers**, mark owned keys · movement trail · raid time left (estimate) + **Raid prep** (the map's quest objectives, extract conditions, boss chances, hazards and what to bring on one screen) + **area labels** (KO/EN/RU) + **resize the map directly** ('Map size' under the map → drag edge handles for width and height) + side-by-side **map above or below** (portrait monitors, feedback #62) + **Setup check** (Settings) + 'In progress (from the app)' on the guide's story page + map buttons in one row right under the map + **capture box auto-fit** (older ultrawide installs, other monitors; a box you adjusted is left alone) + book button → guide item dictionary + fixed the window disappearing when toggling side-by-side after F2, a flash when switching, the row under the map being cut off and the card shaking while resizing the map + state fixes (Close ✕ the second time, chosen map resetting, …) + Smart App Control handling + hardened local price engine + engine crash error names added to diagnostics
- **v1.3.2** — **Map quality-of-life**: choose whether the **side-by-side map sits on the left or right** (Settings → Map → Map side, default right — contributed by ahastings, thank you!) + drop the minimap near a screen corner or edge and it **snaps into place** (can be turned off) + **keep a minimap over the game while the side-by-side big map is on another monitor** (Settings) + the map's **Party and Minimap buttons were pushed off-screen** below the target list → now one row right under the map with the map picker and size + a downloaded update now **installs the next time you start the app**, even after shutting down the PC (postponed while the game is running) + main-story objectives checked on the guide site now disappear from the app map (the link never worked because of an app-side issue; just opening a chapter page no longer switches the map's chapter) + faster item reading on 4K screens + Send map data (when on): coordinates with an unknown map are no longer sent · stops sending and stops asking when collection is closed + cleaned up source and license credits (bottom of Settings · THIRD_PARTY_NOTICES.txt)
- **v1.3.1** — **First-run tour + stability & speed**: on first launch a **quick tour** walks through each header button (F2, moving the window, Recent, Map, side-by-side, Settings, Hide — it opens the map and side-by-side view to show layers, My exits, map tools, Party and resizing; replay it from Settings) + fixed lag and jittering text when moving the window with Settings open (jitter kept going after stopping at 125% scaling) + fixed the window flickering back and forth when moved to a monitor with different scaling or left across two monitors + if the minimap or card covers your gear, turn on **'Step aside on mouse-over'** in Settings (in game, hovering makes it see-through and clicks go to the game; off by default — feedback #58 · hold Ctrl while hovering when you need to click the overlay) + the map now **switches during the raid loading screen** (exits and quest spots first; position and distances from the first screenshot) + fixed some of your exits being missed from the exit-list screenshot (e.g. 4 of 6 on Streets) + fixed the map chip not switching to PMC in PVE after screenshotting the exit list (previous raid's side carried over; now detected from your exits) + fewer in-game frame drops on screenshots/lookups (fewer CPU cores for text reading, price engine below game priority, skipped when the shared screenshot key shows no tooltip) + when the developer replies to your feedback it now shows in the app as **'💬 Reply from the developer'** (still anonymous) + the first map after launching no longer takes ~5 s + less than half the CPU while the card/minimap is shown and while idle + price lists are refreshed only for the game language/mode you use (fewer CPU spikes every 10 min) + fixed 'Recent' entries showing 'no results' or a similarly named item after changing the game language + F2 is fast again on PCs where it got slower since 1.2.7 (especially 1920×1080; the tooltip-wait check missed on screens other than 2560×1440 — fixed, and it turns itself off if it still keeps missing) + the price engine no longer dies once after a quick relaunch/update (waits for the port) + 'starting up' notice right after launch + if your antivirus quarantines the price engine (tarkov-server.exe) you now get restore/exception steps right away instead of 'auto-recovering' + first-time users see header icon labels and a one-line hint on key settings + wiki data attribution (map note and bottom of Settings) + optional **Send map data**: asked once when you launch the app (off by default); when on, only screenshot coordinate numbers are sent about once a day to improve the map — untick it in Settings to stop
- **v1.3.0** — **👥 Party rooms + 🗺️ map overhaul**: **Party** in the map panel → create a room and share the 6-digit code to see each other's positions (up to 5, nicknames/aliases) + **minimap mode** (just the map, small, over the game, move it with ⠿) + quest dots **per floor you are viewing** (other floors dimmed + floor name, click to switch) + **my exits only** (screenshot with the extract list (O) open and only this raid's usable extracts remain) + **automatic PMC/Scav raid detection** (extract chips) + fixed the Reserve map image being offset north/south + screenshot pickup 1 s → 0.4 s + map options shown before a map is chosen. Card: **flea net** (after fees), keep notice, what no-price items are for, **your faction** (BEAR/USEC — other faction's quests hidden). **Start card** for first-time users (F2 · screenshot key · ⚙) and a **User manual** button at the top of Settings ([manual](https://tarkov.aquapado.com/guide/en/manual/)), **Show in taskbar** (on by default, off = tray only), **Simplified Chinese UI** (contributor translation). Fixes: card vanishing when hovered (#55), card vanishing when dragged across monitors, window growing then shrinking when maximized, 'looking up…' flashing on every out-of-inventory screenshot when the lookup key is shared with the screenshot key. Feedback can **attach diagnostics** (optional, off by default).
- **v1.2.7** — **Waits for the inventory tooltip**: pressing F2 before the tooltip appears now waits briefly (up to 0.6 s) and reads the tooltip instead of the slot text (ground labels are read immediately) + far fewer false matches on empty spots + fixed a second lookup firing when Shift is released before F2 + **New items**: a miss refreshes the item list right away, cards tell **'Not tradeable' (flea-banned) from 'No price yet' (new item)**, and a note right after a game update + 📖 buttons on cards, quests and hideout rows open **our guide** + first-setup helper after 3 misses in a row + **Map**: resizable, remembered side-by-side window (feedback #54), cards above / map below on portrait monitors (#53), Shift+F2 hides the map panel too, 🔒 view lock (new screenshots keep your view), 'Bigger me', **extract objectives such as 'use the vehicle extract' are marked** (e.g. Burning Rubber on Ground Zero), one-line reason when no quests show + with 'Pass the lookup key to the game too', hiding with Shift+F2 no longer pops back on the resulting screenshot and an empty-spot F2 no longer leaves the last card + one-click switch from portable to installer + first-run stats notice matches what is actually sent
- **v1.2.6** — **🗺️ New: in-game map**: press the game's screenshot key (PrtScn by default) and the map shows **extracts, transits, active quest objectives, boss zones and main-story objectives with direction and distance from where you stand** + **'Side-by-side map'** in Settings fills your monitor with price cards on the left and the full map on the right (or takes over a second monitor) + the **door a looked-up key opens** on the current map + no game memory is read — only the coordinates the game writes into screenshot file names and its text logs. Details: objectives of the **10 story chapters** (Tour, Batya…) as purple dots, with the **current chapter inferred from the game log** · boss zones as rounded outlines around spawn points (badge only when the area is unknown), Goons' Water Treatment Plant on Lighthouse included, Rogues shown like snipers (crosshair) · Labs and Labyrinth map images · more sniper spots + with **'Pass the lookup key to the game too'** on, a read shows prices and a miss shows the map, and the card no longer sticks on 'Looking up…' + fixed untradeable variants hiding a priced item + **card block order** setting (feedback #51) + settings panel rework, unified icons, minimize button + **quiet auto-update** (downloads in the background, installs when you close the app; can be turned off) + secondary price source for outages + site sync follows the app's quest server (PvE etc.)
- **v1.2.5** — **Season character support + quest sync overhaul**: pick Settings → Game mode → **Season** for season (KORD BREACH) prices, barters, crafts and hideout info, with season quest progress synced separately (from feedback) + **PvE prestige detected automatically** — quest progress restarts from that moment on its own (no wipe reset needed) + **fixed PvE quests being recorded as PvP** (when the overlay was started before the game, that session's quests went to PvP) + switching characters without restarting the game no longer mixes PvE / Season / PvP progress + **ammo comparison table restored** (empty during the data-source outage, two reports) + **how many items a barter needs (×N)** and a **crafts that use this item** panel (from feedback) + **click hideout / quest rows on the card to mark them done** + new settings 'Highlight last trade' and a 'Service status' page + item misreads fixed (AK-74N matched as AKS-74N, PP-9 Klin ammo table)
- **v1.2.4** — **Quest / barter / craft / hideout info restored during outages**: when the data source (tarkov.dev) is down, v1.2.3 showed prices only; the backup source now supplies **quests, barters, crafts and hideout requirements too** (from feedback: "it doesn't show which quest needs this") + **📖 wiki link button** next to the item name (two user requests) + more reliable anonymous stats (queued and retried instead of dropped on failure — no user-facing change)
- **v1.2.3** — **Data-source outage resilience (hotfix)**: when tarkov.dev's GraphQL API goes down (it had a multi-day outage in July 2026), price lookups used to fail entirely — the app now automatically falls back to a backup data source (json.tarkov.dev) so **flea & trader price lookups keep working**. During the outage barter/quest/craft/hideout info may be missing (prices are fine), and **full features return automatically** once tarkov.dev is back.
- **v1.2.2** — **Same-name mismatch fix** (feedback): looking up items with overlapping names (like the MP9) showed attachments — suppressors, stocks — instead of the gun; now the gun is matched first on name collisions + **Multi-monitor hover fix** (feedback): on dual/multi-monitor setups with different scaling (DPI), fixed the click-through (hover) boundary being miscalculated over the overlay card + **fewer background calls** (anonymous-stats send interval tuned — saves server resources with no user-facing change)
- **v1.2.1** — **Wipe reset** (Settings → Quest sync): after a Tarkov wipe/season start, ignore quest history from before that moment and re-sync fresh — fixes last season's completions resurrecting. Recoverable via 'Manual sync' + **seasonal session guard** (July season prep — quest events from unrecognized new game modes no longer pollute permanent PVP progress) + **full-inventory lookup fix** (when your bag is full and the game shows "Not enough space (ItemName)" centered on screen, the item name is now recognized and priced) + **much faster lookups** (removed redundant network re-checks that ran per unmatched OCR string — measured 2.6s → 0.5s for the same lookup, new-item detection preserved)
- **v1.2.0** — **Russian support (beta)**: Russian UI + Cyrillic item-name OCR for the Russian game client (switch in Settings → Language — beta, feedback welcome!) + **smarter item picking** (when the capture box catches a row of inventory icons, the lookup now prefers the item under your cursor instead of a neighbor — short ammo names at traders misread less) + **tooltip & dual-monitor fixes** + **more accurate stats** (one PC counts once across reinstalls — still no personal data) + **batched telemetry** (fewer background network calls) + in-app announcements in Russian
- **v1.1.4** — **5 user-feedback improvements**: **quest-locked barters labeled** (barters gated behind a quest used to look available — now a 🔒 quest-name badge shows the gate, turning into a green ✓ once the quest tracker sees that quest completed) + **hideout craft preview** (crafts your station level can't run yet stay listed, dimmed with a "Lv N required" badge — plan ahead) + **full-name hover tooltips** (hover short names like 6B5-16 / MBSS to see the full item name — main card, barters, crafts and the ammo matrix) + **ammo-pack row highlight** (looking up a boxed ammo pack, e.g. an M855A1 box, now highlights that round's row in the matrix) + **trade-screen OCR fix** (price labels and "the trader cannot buy this item" lines under the item name no longer pollute the lookup) + **card stays while hovered** (auto-hide used to close the card under your cursor — the countdown now starts only after the cursor leaves) + hideout level settings start expanded
- **v1.1.3** — **focus-steal hotfix** (after the card auto-hid, pressing your hotkey to re-show it pulled keyboard focus onto the overlay, so ESC/Tab went to the overlay instead of the game — your inventory wouldn't close, dangerous mid-raid. The overlay now reappears on top without taking focus; clicking it still activates it for settings/typing) + anonymous stats now note the **lookup-hotkey binding** (default F2 / custom / mouse) and **registration failures** — to tell whether "never pressed F2" users simply rebound the key (never raw search text or screenshots)
- **v1.1.2** — **Pin window 📌** (lock the overlay position so it can't be dragged mid-raid) + **auto-hide toggle** (keep the price card always on screen if you prefer) + **background-only transparency** (dim the card background while text stays crisp) + **hideout FiR badges** (shows which upgrade materials must be Found in Raid) + **install size cut roughly in half** (dead-weight libraries stripped — portable users: delete the old folder and extract fresh) + **more reliable lookups** (missed captures auto-retry with a wider scan, "Failed to fetch" auto-retry + sidecar auto-restart, exact matching for OCR character mix-ups like 0/O & 5/S, rapid F2 no longer stacks duplicate OCR) + **hardened local API** (only the app itself can reach it) + fixed the Korean mouse-hotkey label in the English UI
- **v1.1.1** — **single-instance** (relaunching surfaces the existing window instead of stacking duplicate tray icons) + **"Relaunch as admin" button** when F2 doesn't fire in-game (one-click fix for the Tarkov-runs-elevated UIPI mismatch) + **clearer update flow** (a popup explains the app closes and the installer needs a moment, plus progress text — no more "is it stuck?") + **server-driven announcements** (push in-app notices without an app update) + anonymous stats now include **elevation (admin/non-admin)** and **lookup-failure category** (empty/junk/no_match) for breakage diagnosis — never raw search text or screenshots.
- **v1.1.0** — **In-app feedback** (posts to the DB instead of mailto; optional screenshot, pasted or picked, client-compressed) + **unified drag-resize handle** (bottom-right corner sizes card width/height; in settings it sizes the settings panel — replaces the separate ns-resize bar; absolute-positioned so it tracks the visible corner) + **"untradeable" notice** when an item has no flea AND no trader price (new quest keycards from Icebreaker read as broken otherwise) + **ground-loot OCR fix** (the tooltip-background HSV filter was dropping ground labels that sit on the game world — skipped for ground captures) + **dynamic caliber formatting** (new ammo calibers auto-format e.g. 762x51→7.62x51 without a code edit) + **opt-out anonymous stats** with lookup-outcome telemetry (nomatch/noprice + matched item id) for post-patch breakage detection + ad slot replaced with a donation nudge.
- **v1.0.11** — **Capture-region modal** with a cyan crosshair marking the mouse reference point + finer-grained sliders (±500 offset, 1000 max) + **dual-monitor recovery** (auto-snap to primary on startup when the saved position is off-screen + new tray menu "Recover position") + **OCR robustness**: multi-candidate fragment retry with score-based selection so the actual tooltip text wins over icon-baked labels (RatCola, M882…), plus prefix fallback for long item names that exceed the capture box + **ammo-box matrix** (hovering ammo packs now opens the caliber-comparison panel) + **Icebreaker (0.16) compatibility** — new calibers `.308 ME` and `9.3x64` displayed properly + lookup hot-path micro-optimizations.
- **v1.0.10** — **Auto-update** (toggle on → get notified, click 'Install now', done) + **Hideout level tracker** (set your current upgrade level per station in Settings → completed stations dim out on the price card automatically) + **per-mode quest tracking** (PVP/PVE stored separately) + manual folder picker for quest sync + quest display mode dropdown.
- **v1.0.9** — Installer now auto-closes the running overlay before install/upgrade (no more half-uninstalled state). New **Game language** setting separate from UI language — for players running an English EFT client with a Korean UI (or vice versa). Quest-sync label clarified.
- **v1.0.8** — QHD/4K auto-scaling on first launch + **live preview rectangles** (red/yellow boxes follow cursor) for the capture-region editor + slider-with-text fields + drag-resizable settings panel + fast junk-OCR rejection (2-minute hang → instant empty) + design-token cleanup (brighter greys for transparent-mode readability, explicit Korean font fallback).
- **v1.0.7** — Inline ammo-comparison matrix (auto-shows on weapon/round captures, sortable by penetration with AC1-6 dots) + ground-item capture fallback + shortName alias matching for English OCR + S/A/B/C/D loot-tier badges (₽-per-slot weighted by Kappa/quest needs) + admin-rights warning banner.
- **v1.0.6** — Tracker now recognizes live EFT (BSG launcher) install layout. New "Hideout upgrade requirements" panel on the lookup card.
- **v1.0.5** — Quest auto-sync via EFT log parsing. Portable README encoding fix. Fullscreen FAQ.
- **v1.0.4** — Fixes: scrollbar lingering after auto-hide, F2 not working after X-to-tray, tray notification spamming on every X click, etc.
- **v1.0.3** — Game mode label simplified to 'PVP', README polish
- **v1.0.2** — PayPal donate tab added (international users)
- **v1.0.1** — Font-size-change card cropping fixed, font range 12–20px, copyright notice
- **v1.0.0** — Public release

Full history: [Releases](https://github.com/pado8/tarkov-price-overlay-releases/releases)

---

## 💝 Donate

If this helps you, donations are appreciated. Two options in Settings → Donate:

- **KakaoPay** (Korea)
- **PayPal** — [paypal.me/tarkovoverlay](https://paypal.me/tarkovoverlay) (international)

---

## Code Signing
This project uses the SignPath Foundation for code signing.

---

## 📜 License / Disclaimer

- Price data: [tarkov.dev](https://tarkov.dev) (community-maintained EFT database)
- Third-party license notices (MIT texts etc.): [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt) — also shipped with the installer and portable ZIP
- This is an **unofficial tool, not affiliated with Battlestate Games**
- *Escape from Tarkov* and related assets are trademarks/copyright of Battlestate Games Limited
- © 2026 pado
